import { Link } from "react-router-dom";
import { Logo } from "@/components/Logo";
import { he } from "@/i18n/he";
import "./login.css";

/** Entry page on the brand bordeaux: Kitchen, or Branch → one of the two branches.
 *  Identity is established only by signing in on the chosen portal. */
export function PortalHome() {
  return (
    <div className="portal">
      <Logo className="portal__logo" />
      <p className="portal__tagline">{he.portal.subtitle}</p>
      <div className="portal__cards">
        <Link className="portal__card" to="/login/kitchen">
          <span className="portal__kind">Kitchen</span>
          <span className="portal__name">{he.login.kitchenTitle}</span>
          <span className="portal__desc">{he.login.kitchenSub}</span>
        </Link>
        <div className="portal__card portal__card--branch">
          <span className="portal__kind">Branch</span>
          <span className="portal__name">{he.login.branchTitle}</span>
          <div className="portal__branches">
            <Link className="portal__branch" to="/login/branch?b=rosh">
              ראש העין
            </Link>
            <Link className="portal__branch" to="/login/branch?b=ramat">
              רמת השרון
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
