import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api";

export type DocSlug = "work" | "delivery" | "receipt";
const PDF_KIND: Record<DocSlug, "work-pdf" | "delivery-pdf" | "receipt-pdf"> = {
  work: "work-pdf",
  delivery: "delivery-pdf",
  receipt: "receipt-pdf",
};

/**
 * Opens a document. Against the real server this is the server-generated PDF itself (Chromium
 * rendered, Hebrew/RTL, access-checked per request) opened in a new tab, which works the same on
 * phones and desktops. In the prototype it is the in-app print view.
 */
export function DocLink({ orderId, slug, portal, className, children }: { orderId: number; slug: DocSlug; portal: "branch" | "kitchen"; className?: string; children: ReactNode }) {
  const url = api.documentUrl(orderId, PDF_KIND[slug]);
  if (url) {
    return (
      <a className={className} href={url} target="_blank" rel="noopener">
        {children}
      </a>
    );
  }
  return (
    <Link className={className} to={`/${portal}/orders/${orderId}/document/${slug}`}>
      {children}
    </Link>
  );
}
