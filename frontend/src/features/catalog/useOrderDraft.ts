import { useCallback, useMemo, useState } from "react";
import type { OrderItemIn, Product, ProductCategory } from "@/api/types";

export interface DraftLine {
  key: string;
  name: string;
  category: ProductCategory;
  quantity: number;
  product?: Product;
  newProduct?: { name: string; category: ProductCategory };
}

/** The in-progress order on the catalog screen. Quantities are integer units. */
export function useOrderDraft() {
  const [lines, setLines] = useState<Record<string, DraftLine>>({});
  const [notes, setNotes] = useState("");

  const setProductQty = useCallback((product: Product, quantity: number) => {
    setLines((prev) => {
      const key = `p${product.id}`;
      const next = { ...prev };
      if (quantity <= 0) delete next[key];
      else next[key] = { key, name: product.name, category: product.category, quantity, product };
      return next;
    });
  }, []);

  const addNewProduct = useCallback((name: string, category: ProductCategory, quantity: number) => {
    const key = `n${Date.now()}`;
    setLines((prev) => ({ ...prev, [key]: { key, name, category, quantity, newProduct: { name, category } } }));
  }, []);

  const setLineQty = useCallback((key: string, quantity: number) => {
    setLines((prev) => {
      const next = { ...prev };
      if (quantity <= 0) delete next[key];
      else if (next[key]) next[key] = { ...next[key], quantity };
      return next;
    });
  }, []);

  const clear = useCallback(() => {
    setLines({});
    setNotes("");
  }, []);

  const ordered = useMemo(() => Object.values(lines), [lines]);
  const totals = useMemo(
    () => ({ items: ordered.length, units: ordered.reduce((s, l) => s + l.quantity, 0) }),
    [ordered],
  );

  const toPayload = useCallback(
    (): OrderItemIn[] =>
      ordered.map((l) => (l.product ? { product_id: l.product.id, quantity: l.quantity } : { new_product: l.newProduct!, quantity: l.quantity })),
    [ordered],
  );

  return { lines, ordered, totals, notes, setNotes, setProductQty, addNewProduct, setLineQty, clear, toPayload };
}
