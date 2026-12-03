import { useCallback, useEffect, useImperativeHandle, useRef, useState, forwardRef } from "react";
import { he } from "@/i18n/he";

export interface SignaturePadHandle {
  clear: () => void;
  isEmpty: () => boolean;
  toDataUrl: () => string;
}

/** Mouse/touch/pen signature canvas. Exports PNG with a transparent background (what the API expects). */
export const SignaturePad = forwardRef<SignaturePadHandle, { height?: number }>(function SignaturePad({ height = 200 }, ref) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);
  const last = useRef<{ x: number; y: number } | null>(null);
  const [strokes, setStrokes] = useState(0);

  const scale = useCallback(() => {
    const c = canvasRef.current!;
    const dpr = window.devicePixelRatio || 1;
    const rect = c.getBoundingClientRect();
    const ctx = c.getContext("2d")!;
    const snapshot = c.width ? ctx.getImageData(0, 0, c.width, c.height) : null;
    c.width = Math.round(rect.width * dpr);
    c.height = Math.round(rect.height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.lineWidth = 2.4;
    ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue("--ink").trim() || "#17221d";
    if (snapshot && snapshot.width === c.width) ctx.putImageData(snapshot, 0, 0);
  }, []);

  useEffect(() => {
    scale();
    const ro = new ResizeObserver(scale);
    ro.observe(canvasRef.current!);
    return () => ro.disconnect();
  }, [scale]);

  const point = (e: PointerEvent | React.PointerEvent) => {
    const rect = canvasRef.current!.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  };
  const down = (e: React.PointerEvent) => {
    drawing.current = true;
    last.current = point(e);
    canvasRef.current!.setPointerCapture(e.pointerId);
  };
  const move = (e: React.PointerEvent) => {
    if (!drawing.current || !last.current) return;
    const ctx = canvasRef.current!.getContext("2d")!;
    const p = point(e);
    ctx.beginPath();
    ctx.moveTo(last.current.x, last.current.y);
    ctx.lineTo(p.x, p.y);
    ctx.stroke();
    last.current = p;
  };
  const up = () => {
    if (drawing.current) setStrokes((s) => s + 1);
    drawing.current = false;
    last.current = null;
  };

  useImperativeHandle(ref, () => ({
    clear: () => {
      const c = canvasRef.current!;
      c.getContext("2d")!.clearRect(0, 0, c.width, c.height);
      setStrokes(0);
    },
    isEmpty: () => strokes === 0,
    toDataUrl: () => canvasRef.current!.toDataURL("image/png"),
  }));

  return (
    <div className="sigpad">
      <canvas
        ref={canvasRef}
        className="sigpad__canvas"
        style={{ height }}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        onPointerLeave={up}
        aria-label={he.receive.signature}
        role="img"
      />
      {strokes === 0 && <span className="sigpad__hint">{he.receive.signatureHint}</span>}
    </div>
  );
});
