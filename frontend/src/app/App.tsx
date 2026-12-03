import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, createHashRouter, Navigate, RouterProvider } from "react-router-dom";
import { AuthProvider } from "@/auth/AuthContext";
import { ToastProvider } from "@/components/ui/Toast";
import { Shell } from "./Shell";
import { PortalHome } from "@/pages/PortalHome";
import { LoginPage } from "@/pages/LoginPage";
import { CatalogPage } from "@/features/catalog/CatalogPage";
import { BranchOrdersPage } from "@/features/orders/BranchOrdersPage";
import { BranchOrderPage } from "@/features/orders/BranchOrderPage";
import { ReceivePage } from "@/features/receive/ReceivePage";
import { KitchenDashboard } from "@/features/kitchen/KitchenDashboard";
import { KitchenOrderPage } from "@/features/kitchen/KitchenOrderPage";
import { ProductsPage } from "@/features/kitchen/ProductsPage";
import { UsersPage } from "@/features/kitchen/UsersPage";
import { AnalyticsPage } from "@/features/analytics/AnalyticsPage";
import { DocumentPage } from "@/features/documents/DocumentPage";

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: true, staleTime: 5_000 } },
});

// Route table per docs/05-FRONTEND.md. The single-file prototype uses hash routing.
const routes = [
  { path: "/", element: <PortalHome /> },
  { path: "/login/branch", element: <LoginPage portal="branch" /> },
  { path: "/login/kitchen", element: <LoginPage portal="kitchen" /> },
  {
    path: "/branch",
    element: <Shell role="CUSTOMER" />,
    children: [
      { index: true, element: <Navigate to="catalog" replace /> },
      { path: "catalog", element: <CatalogPage /> },
      { path: "orders", element: <BranchOrdersPage /> },
      { path: "orders/:id", element: <BranchOrderPage /> },
      { path: "orders/:id/document/:kind", element: <DocumentPage /> },
      { path: "receive/:id", element: <ReceivePage /> },
    ],
  },
  {
    path: "/kitchen",
    element: <Shell role="SUPPLIER" />,
    children: [
      { index: true, element: <Navigate to="dashboard" replace /> },
      { path: "dashboard", element: <KitchenDashboard /> },
      { path: "orders", element: <KitchenDashboard /> },
      { path: "orders/:id", element: <KitchenOrderPage /> },
      { path: "orders/:id/document/:kind", element: <DocumentPage /> },
      { path: "products", element: <ProductsPage /> },
      { path: "analytics", element: <AnalyticsPage /> },
      { path: "reports", element: <AnalyticsPage /> },
      { path: "users", element: <UsersPage /> },
    ],
  },
  { path: "*", element: <Navigate to="/" replace /> },
];

const router = import.meta.env.VITE_ROUTER === "hash" ? createHashRouter(routes) : createBrowserRouter(routes);

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <RouterProvider router={router} />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}
