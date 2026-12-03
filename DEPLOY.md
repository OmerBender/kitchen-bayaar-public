# פריסה לייצור — מערכת הזמנות המטבח המרכזי

מדריך התקנה, עדכון, גיבוי ושחזור. כל הפקודות מורצות על השרת, מתוך תיקיית הפרויקט.

## ארכיטקטורה

```
אינטרנט ──HTTPS:443──▶ Caddy ──http──▶ app (FastAPI + React + Chromium ל-PDF) ──▶ PostgreSQL 16
                        │                 │
                        │                 └─ volume "storage": חתימות וקובצי PDF (פרטי)
                        └─ תעודת TLS אוטומטית (Let's Encrypt)
```

- רק Caddy חשוף לאינטרנט (פורטים 80/443). האפליקציה ומסד הנתונים חיים ברשת פנימית של Docker
  ואין להם `ports` כלל.
- האפליקציה והממשק מוגשים מאותו מקור (origin), ולכן עוגיית ה-Session (HttpOnly, Secure, SameSite=Lax)
  ו-CSRF עובדים בלי הגדרות Cross-Site. CORS מוגבל ל-`https://DOMAIN` בלבד.
- Content-Security-Policy של הממשק: `default-src 'self'` — אין סקריפטים, גופנים או חיבורים לצד שלישי
  (הגופן Heebo מוגש מהשרת עצמו).
- כל הסודות (סיסמת DB, סיסמאות המשתמשים) מגיעים ממשתני סביבה בקובץ `.env` שאינו נכנס לגיט.

## דרישות שרת

- מכונה עם Docker Engine + Docker Compose v2 (Ubuntu 22.04/24.04 מומלץ).
- 2 vCPU, 2–4 GB RAM (Chromium להפקת PDF צורך ~300 MB בזמן עבודה), 20 GB דיסק.
- שם דומיין (למשל `orders.<your-domain>.co.il`) עם רשומת A/AAAA שמצביעה לכתובת השרת, ופורטים 80 ו-443 פתוחים.

## התקנה ראשונה

```bash
# 1. קוד
git clone <repo-url> kitchen && cd kitchen        # או העתקת התיקייה לשרת

# 2. משתני סביבה
cp .env.production.example .env
nano .env    # DOMAIN, POSTGRES_PASSWORD, ושש הערכים SEED_* (סיסמאות לפי הכללים ב"התחברות וסיסמאות" להלן, שונות זו מזו)

# 3. בנייה והרצה
docker compose -f docker-compose.prod.yml up -d --build

# 4. בדיקה
docker compose -f docker-compose.prod.yml ps                      # שלושת השירותים "running / healthy"
docker compose -f docker-compose.prod.yml logs -f app             # "applying database migrations", "Seed finished", "Uvicorn running"
curl -s https://$DOMAIN/api/v1/ready                               # {"status":"ready"}
```

בעלייה הראשונה הקונטיינר `app` מריץ אוטומטית: `alembic upgrade head` → יצירת שני הסניפים ושלושת
המשתמשים (אם אינם קיימים) → טעינת הקטלוג האמיתי (`backend/seed/catalog.json`, 22 מוצרים). כל
הפעולות האלה אידמפוטנטיות: הרצה חוזרת לא יוצרת כפילויות ולא משנה משתמשים או מוצרים קיימים.
הקטלוג נטען **רק כשטבלת המוצרים ריקה** (עלייה ראשונה), כך שהפעלה מחדש או עדכון גרסה לעולם
לא מחזירים מוצר ששונה שמו או הושבת בממשק המטבח. כדי לא לטעון קטלוג בכלל: `SEED_CATALOG=none` ב-`.env`.
הטעינה מזהה מוצר לפי שם גם אם הושבת, ולכן לעולם לא תחזיר לפעילות מוצר שהמטבח השבית ולא תיצור כפילות.
אין להוסיף `--deactivate-unlisted` לעלייה האוטומטית: הוא היה משבית מוצרים שהמטבח הוסיף מהממשק.

פותחים `https://DOMAIN/` → מסך הכניסה (Kitchen / Branch). נכנסים עם שמות המשתמש והסיסמאות שהוגדרו ב-`.env`.

## עדכון גרסה

```bash
cd kitchen
git pull                                   # או העתקת הקבצים החדשים
docker compose -f docker-compose.prod.yml build app
docker compose -f docker-compose.prod.yml up -d app     # מיגרציות רצות אוטומטית בעלייה
docker compose -f docker-compose.prod.yml logs --tail=50 app
```

Downtime של כמה שניות בלבד. ה-volumes (מסד נתונים, קבצים, תעודות) אינם נמחקים.

## גיבוי ושחזור

```bash
./deploy/backup.sh /srv/backups            # pg_dump + ארכיון תיקיית החתימות/PDF; שומר 30 יום
```

מומלץ ב-cron יומי (למשל 02:30) ולהעתיק את התיקייה גם מחוץ לשרת (rclone / S3 / NAS):
```
30 2 * * * cd /srv/kitchen && ./deploy/backup.sh /srv/backups >> /var/log/kitchen-backup.log 2>&1
```

שחזור (עוצר את האפליקציה לזמן השחזור):
```bash
./deploy/restore.sh /srv/backups/db-20261101-023000.dump /srv/backups/storage-20261101-023000.tar.gz
```

## ניהול שוטף

| פעולה | פקודה |
|---|---|
| לוגים חיים | `docker compose -f docker-compose.prod.yml logs -f app` |
| לוג גישה של Caddy | ב-volume `caddy_data` תחת `/data/access.log` |
| שינוי סיסמה של אחד המשתמשים | בממשק המטבח → "משתמשים" (דורש את סיסמת מנהל/ת המטבח), או בשרת: `docker compose -f docker-compose.prod.yml exec app python -m app.accounts set-password <username>` (מבקש את הסיסמה פעמיים, מוסתר; ראו "איפוס סיסמאות בשרת") |
| מצב החשבונות (כניסה אחרונה, מכשירים מחוברים) | `docker compose -f docker-compose.prod.yml exec app python -m app.accounts list` |
| ניתוק חשבון מכל המכשירים (ללא שינוי סיסמה) | בממשק המטבח → "משתמשים", או `docker compose -f docker-compose.prod.yml exec app python -m app.accounts revoke-sessions <username>` |
| טעינת קטלוג מעודכן מקובץ | `docker compose -f docker-compose.prod.yml run --rm -v $PWD/my-catalog.json:/tmp/c.json app python -m app.seed --catalog /tmp/c.json` |
| השבתת מוצרי דוגמה/מוצרים שאינם בקטלוג (חד־פעמי, לא מוחק) | `docker compose -f docker-compose.prod.yml run --rm app python -m app.seed --catalog seed/catalog.json --deactivate-unlisted` |
| בדיקת תקינות | `GET /api/v1/health` (תהליך חי), `GET /api/v1/ready` (מסד הנתונים עונה) |
| עצירה / הפעלה | `docker compose -f docker-compose.prod.yml stop` / `start` |

ניהול הקטלוג היומיומי (הוספה, שינוי שם/קטגוריה, השבתה) נעשה מתוך ממשק המטבח → "קטלוג".
השבתה מסתירה מוצר מהסניפים ושומרת את כל ההיסטוריה והדוחות; מחיקה אינה אפשרית בכוונה.

## משתני סביבה (`.env`)

| משתנה | משמעות |
|---|---|
| `DOMAIN` | שם המארח הציבורי; Caddy מנפיק עבורו תעודה |
| `POSTGRES_DB/USER/PASSWORD` | מסד הנתונים (פנימי בלבד) |
| `SEED_KITCHEN_USERNAME/PASSWORD` | משתמש המטבח. הסיסמה משמשת **רק ליצירת החשבון בעלייה הראשונה**; אחרי כן אפשר למחוק את שורת ה-PASSWORD |
| `SEED_ROSH_HAAYIN_USERNAME/PASSWORD` | סניף ראש העין (כנ"ל) |
| `SEED_RAMAT_HASHARON_USERNAME/PASSWORD` | סניף רמת השרון (כנ"ל) |
| `SESSION_ABSOLUTE_HOURS` (12) | אורך חיים מרבי של התחברות רגילה (ללא "זכור אותי") |
| `SESSION_IDLE_MINUTES` (120) | התחברות רגילה מסתיימת אחרי חוסר פעילות כזה |
| `SESSION_REMEMBER_DAYS` (30) | אורך חיים של התחברות עם "זכור אותי" (ללא ניתוק על חוסר פעילות) |
| `LOGIN_MAX_ATTEMPTS` (5) / `LOGIN_WINDOW_SECONDS` (300) / `LOGIN_LOCKOUT_MAX_SECONDS` (900) | הגבלת ניסיונות כניסה: אחרי 5 כישלונות (לכל שם משתמש ולכל כתובת) נעילה של 5 דקות, שמוכפלת בכל חזרה עד 15 דקות |
| `PASSWORD_MIN_LENGTH` (8) | אורך מינימלי של סיסמה (לא פחות מ-6). סיסמאות פשוטות מותרות |
| `WEB_CONCURRENCY` (1) | מספר תהליכי uvicorn. מומלץ 1 (הגבלת ניסיונות הכניסה נשמרת בזיכרון התהליך) |
| `SEED_CATALOG` | קובץ הקטלוג שנטען **רק בעלייה הראשונה** (כשאין עדיין מוצרים), או `none` |

## אבטחת רשת ו-Proxy

- **רק Caddy חשוף** (פורטים 80/443). השרת והאפליקציה ומסד הנתונים נמצאים ברשתות Docker פנימיות
  (`internal: true`) ללא פורטים מפורסמים וללא גישה לאינטרנט, כך שאי אפשר לפנות ל-FastAPI ישירות
  ולעקוף את Caddy.
- **כותרות Forwarded:** Caddy אינו סומך על אף proxy קודם, ומגדיר מחדש `X-Forwarded-For`,
  `X-Forwarded-Proto` ו-`X-Forwarded-Host` לפי מה שהוא עצמו ראה, ומוחק `Forwarded` ו-`X-Real-IP`
  שהגיעו מהלקוח.
- **Uvicorn** מקבל את הכותרות האלה רק מהכתובת הקבועה של Caddy (`172.30.10.10`,
  `FORWARDED_ALLOW_IPS`). האפליקציה מסרבת לעלות אם הערך ריק או מכיל `*`. קוד האפליקציה אינו קורא
  כותרות Forwarded בעצמו, ולכן זיוף `X-Forwarded-For` לא עוקף את הגבלת ניסיונות הכניסה.
- **Cookies:** `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/api`, ללא Domain. במצב Production
  האפליקציה מסרבת לעלות עם `COOKIE_SECURE=false` או עם CORS שאינו `https://`. הדגל Secure נקבע
  מהתצורה ולא מ-`X-Forwarded-Proto`, כך שזיוף הכותרת לא משנה אותו.
- **חומת אש בשרת:** מומלץ לאפשר נכנס רק 22 (SSH, עדיף מכתובות מוכרות), 80 ו-443.
- אם רשת `172.30.10.0/24` כבר תפוסה בשרת, יש לשנות אותה ב-`docker-compose.prod.yml` יחד עם
  `ipv4_address` של Caddy ו-`FORWARDED_ALLOW_IPS` (שלושתם חייבים להתאים; בדיקה אוטומטית מוודאת זאת).

## התחברות וסיסמאות

החלטת מוצר (2026-11-02): לעובדים מותרות סיסמאות פשוטות וקלות לזכירה. ההגנה מפני ניחוש היא
הגבלת הניסיונות, לא אורך הסיסמה. הכללים נאכפים בשרת בכל מקום שבו נקבעת סיסמה (seed, מסך
"משתמשים", הפקודה `app.accounts`), והם זהים לגרסה המומלצת ב-NIST SP 800-63B (אורך מינימלי,
ללא דרישות הרכב, רשימת חסימה, הגבלת קצב):

- **מדיניות סיסמה:** לפחות `PASSWORD_MIN_LENGTH` תווים (ברירת מחדל 8, לא פחות מ-6), עד 128;
  לא רווח בתחילת/סוף הסיסמה; לא מכילה את שם המשתמש; לא סיסמה נפוצה, רצף מקלדת או תו חוזר
  (למשל `password1`, `12345678`, `qwerty`, `kitchen2026`); לכל חשבון סיסמה משלו, שונה מהנוכחית.
  דוגמאות שמתקבלות: `maple-tree-01`, `river-stone-02`, `paper-boat-4`. ההודעות בעברית ולעולם לא מכילות את הסיסמה.
- **הגבלת ניסיונות:** אחרי `LOGIN_MAX_ATTEMPTS` (5) כישלונות בתוך `LOGIN_WINDOW_SECONDS` (5 דקות),
  לכל שם משתמש ולכל כתובת IP בנפרד, החשבון/הכתובת נעולים ל-5 דקות; כל נעילה חוזרת מכפילה את ההמתנה
  עד `LOGIN_LOCKOUT_MAX_SECONDS` (15 דקות). בזמן נעילה גם הסיסמה הנכונה נדחית (429 עם `Retry-After`),
  כך שמנחש לא לומד דבר, וניסיונות בזמן הנעילה אינם מאריכים אותה. כניסה מוצלחת מאפסת את המונה.
  אותה הגבלה חלה על אימות הסיסמה במסך "משתמשים". התקציב התוצאתי (~5 ניחושים ל-15 דקות לחשבון)
  הופך ניחוש מקוון של סיסמה בת 8 תווים לבלתי מעשי. בזמן נעילה גם העובד/ת ממתינים — זו ההשלכה
  המכוונת של סיסמאות פשוטות.
- **"זכור אותי" במסך הכניסה:** ללא סימון — התחברות רגילה: עד `SESSION_ABSOLUTE_HOURS` (12 שעות)
  וניתוק אחרי `SESSION_IDLE_MINUTES` (120 דקות) ללא פעילות. רענונים אוטומטיים של מסך שאיש לא נוגע
  בו אינם נחשבים פעילות (הדפדפן מסמן אותם ב-`X-Background: 1`; הכותרת יכולה רק לקצר התחברות, לא
  להאריך). עם סימון — עד `SESSION_REMEMBER_DAYS` (30 יום) במכשיר הזה, ללא ניתוק על חוסר פעילות.
  העוגייה נשארת HttpOnly / Secure / SameSite=Lax; ההבדל היחיד הוא אורך החיים של הסשן בשרת ושל העוגייה.
- **יציאה** מבטלת את הסשן בשרת גם עם "זכור אותי" (העוגייה הישנה נדחית מיד).
- **שינוי סיסמה** (בממשק או בשרת) מחליף את ה-hash (Argon2id) ומבטל את **כל** הסשנים של אותו
  משתמש, בטרנזקציה אחת. גם מנהל/ת שמשנים את הסיסמה של עצמם מנותקים ונכנסים שוב. בנוסף, סשן
  שנוצר לפני מועד שינוי הסיסמה נדחה בכל מקרה (`users.password_changed_at`).
- **מסך "משתמשים"** (מטבח בלבד; הסניפים מקבלים 403 מהשרת): שלושת החשבונות, כניסה אחרונה, מועד שינוי
  הסיסמה האחרון ומספר המכשירים המחוברים; שינוי סיסמה (דורש את סיסמת המנהל/ת הנוכחית) ו"ניתוק מכל
  המכשירים". אין יצירה או מחיקה של משתמשים — בדיוק שלושה חשבונות.
- כל ההתחברויות הפעילות מהגרסה הקודמת ממשיכות לעבוד אחרי העדכון (המיגרציה מוסיפה עמודות בלבד).

## איפוס סיסמאות בשרת (DigitalOcean) — נוהל מלא

הנוהל מתאים לשרת שכבר רץ עם הגרסה הקודמת. **הוא אינו נוגע בהזמנות, בחתימות, במסמכים או במסד
הנתונים מעבר להוספת שלוש עמודות; הסיסמאות הקיימות נשארות בתוקף עד שלב 4, שמורץ במפורש.**

```bash
# 0. התחברות לשרת ומעבר לתיקיית הפרויקט (הנתיב כפי שהותקן; כאן לדוגמה /srv/kitchen)
ssh root@<SERVER-IP>
cd /srv/kitchen

# 1. גיבוי לפני כל שינוי (pg_dump + ארכיון החתימות/PDF)
./deploy/backup.sh /srv/backups
ls -lh /srv/backups | tail -3

# 2. עדכון הקוד ובנייה (מיגרציה 0007 רצה אוטומטית בעלייה: עמודות חדשות בלבד, שום שורה לא משתנה)
git pull        # או העתקת הגרסה המעודכנת לשרת (scp/rsync), אם השרת לא עובד מול GitHub
docker compose -f docker-compose.prod.yml build app
docker compose -f docker-compose.prod.yml up -d app
docker compose -f docker-compose.prod.yml logs --tail=40 app   # לוודא: "Running upgrade 0006 -> 0007", "Seed finished", "Uvicorn running"
curl -s https://$DOMAIN/api/v1/ready                             # {"status":"ready"}

# 3. מצב החשבונות לפני האיפוס (ללא סודות): כניסה אחרונה, מועד שינוי סיסמה, מכשירים מחוברים
docker compose -f docker-compose.prod.yml exec app python -m app.accounts list

# 4. איפוס הסיסמאות — חשבון אחרי חשבון. הפקודה מבקשת את הסיסמה החדשה פעמיים (לא מוצגת, לא נרשמת
#    בהיסטוריית ה-shell), בודקת אותה מול המדיניות, מחליפה את ה-hash ומנתקת את החשבון מכל המכשירים.
#    שמות המשתמש הם הערכים של SEED_*_USERNAME ב-.env (ברירת מחדל: kitchen, rosh-haayin, ramat-hasharon).
docker compose -f docker-compose.prod.yml exec app python -m app.accounts set-password kitchen
docker compose -f docker-compose.prod.yml exec app python -m app.accounts set-password rosh-haayin
docker compose -f docker-compose.prod.yml exec app python -m app.accounts set-password ramat-hasharon

# 5. אימות: מועד "password changed" עודכן ו-0 sessions לכל חשבון; ואז כניסה בדפדפן עם הסיסמאות החדשות
docker compose -f docker-compose.prod.yml exec app python -m app.accounts list

# 6. מומלץ: להסיר את הסיסמאות הישנות מ-.env (הן שימשו רק ליצירת החשבונות ואינן נחוצות עוד).
#    משאירים את שורות ה-USERNAME. אחרי העריכה: הפעלה מחדש לא נדרשת, אבל מותרת (`up -d app`).
nano .env     # למחוק/לרוקן את SEED_KITCHEN_PASSWORD, SEED_ROSH_HAAYIN_PASSWORD, SEED_RAMAT_HASHARON_PASSWORD
```

הערות:

- אם `exec` נכשל עם "the input device is not a TTY" (למשל מתוך סקריפט), אפשר להזין את הסיסמה
  משורת קלט אחת: `printf '%s\n' "$NEW" | docker compose -f docker-compose.prod.yml exec -T app python -m app.accounts set-password kitchen --password-stdin`
  — ואז יש לדאוג שהמשתנה לא נשמר בהיסטוריה (`unset NEW`; ב-bash רווח לפני פקודה מונע שמירה ב-history כאשר `HISTCONTROL=ignorespace`).
- הפקודה מסרבת לסיסמה שלא עומדת במדיניות או שזהה לסיסמה של חשבון אחר, ולא משנה דבר במקרה כזה.
- **שכחת סיסמת המטבח:** אותה פקודה (`set-password kitchen`) — אין צורך בכניסה לממשק.
- חלופה ישנה, `python -m app.seed --reset-passwords`, עדיין קיימת: היא קוראת את כל שלוש הסיסמאות
  מ-`.env` ומאפסת את שלושתן יחד (ומנתקת את כל המכשירים). הנוהל שלמעלה עדיף כי הסיסמאות לא נכתבות לקובץ.
- אחרי האיפוס העובדים נכנסים שוב בכל מכשיר; מי שמסמן "זכור אותי" נשאר מחובר במכשיר עד 30 יום.

## מה לא כלול (לשיקולכם)

- **הגבלת ניסיונות הכניסה** נשמרת בזיכרון התהליך ומתאפסת בהפעלה מחדש. ברירת המחדל היא תהליך
  אחד, כך שהסף מדויק. עבור חשיפה רחבה יותר כדאי לשמור את המונים במסד הנתונים או ב-Redis.
- **העתק גיבוי מחוץ לשרת** — הסקריפט כותב לדיסק המקומי; ההעתקה החוצה באחריותכם (rclone/S3).
- **ניטור / התראות** — `/api/v1/ready` מתאים ל-UptimeRobot, Better Stack וכדומה.
- **אין מנגנון "שכחתי סיסמה"** בממשק — מנהל/ת המטבח משנה סיסמאות במסך "משתמשים"; אם סיסמת המטבח עצמה נשכחה, האיפוס נעשה בשרת בפקודה שבסעיף "איפוס סיסמאות בשרת" (מערכת סגורה של 3 משתמשים).

## הרצה מקומית ללא Docker (פיתוח)

ראו `README.md` בשורש הפרויקט ("Local setup") ו-`frontend/README.md`.
