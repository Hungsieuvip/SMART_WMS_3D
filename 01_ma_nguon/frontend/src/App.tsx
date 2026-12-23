import React, { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "@/context/AuthContext";
import { ThemeProvider } from "@/context/ThemeContext";
import { ToastProvider } from "@/context/ToastContext";
import { MainLayout } from "@/components/shell/MainLayout";
import { ProtectedRoute } from "@/components/shell/ProtectedRoute";
import { ErrorBoundary } from "@/components/ui/ErrorBoundary";
import { LoadingState } from "@/components/ui/StateViews";
import { isFeatureEnabled, type FeatureFlagKey } from "@/config/featureFlags";
import { LoginPage } from "@/features/auth/LoginPage";
import { ForgotPasswordPage } from "@/features/auth/ForgotPasswordPage";
import { ResetPasswordPage } from "@/features/auth/ResetPasswordPage";
import { ForceChangePasswordPage } from "@/features/auth/ForceChangePasswordPage";

// Route-level code splitting so /login never downloads Three.js, Recharts, or authenticated modules
const DashboardPage = lazy(() =>
  import("@/features/dashboard/DashboardPage").then((m) => ({ default: m.DashboardPage }))
);
const DigitalTwinPage = lazy(() =>
  import("@/features/digital-twin/DigitalTwinPage").then((m) => ({ default: m.DigitalTwinPage }))
);
const ProductsPage = lazy(() =>
  import("@/features/products/ProductsPage").then((m) => ({ default: m.ProductsPage }))
);
const SuppliersPage = lazy(() =>
  import("@/features/suppliers/SuppliersPage").then((m) => ({ default: m.SuppliersPage }))
);
const WarehousesPage = lazy(() =>
  import("@/features/warehouses/WarehousesPage").then((m) => ({ default: m.WarehousesPage }))
);
const StorageLocationsPage = lazy(() =>
  import("@/features/warehouses/StorageLocationsPage").then((m) => ({ default: m.StorageLocationsPage }))
);
const BatchesPage = lazy(() =>
  import("@/features/batches/BatchesPage").then((m) => ({ default: m.BatchesPage }))
);
const TraceabilityPage = lazy(() =>
  import("@/features/traceability/TraceabilityPage").then((m) => ({ default: m.TraceabilityPage }))
);
const InventoryPage = lazy(() =>
  import("@/features/inventory/InventoryPage").then((m) => ({ default: m.InventoryPage }))
);
const CycleCountPage = lazy(() =>
  import("@/features/inventory/CycleCountPage").then((m) => ({ default: m.CycleCountPage }))
);
const InboundPage = lazy(() =>
  import("@/features/operations/InboundPage").then((m) => ({ default: m.InboundPage }))
);
const ProcurementPage = lazy(() =>
  import("@/features/procurement/ProcurementPage").then((m) => ({ default: m.ProcurementPage }))
);
const WorkflowsPage = lazy(() =>
  import("@/features/workflows/WorkflowsPage").then((m) => ({ default: m.WorkflowsPage }))
);
const OutboundPage = lazy(() =>
  import("@/features/operations/OutboundPage").then((m) => ({ default: m.OutboundPage }))
);
const TransfersPage = lazy(() =>
  import("@/features/operations/TransfersPage").then((m) => ({ default: m.TransfersPage }))
);
const QualityControlPage = lazy(() =>
  import("@/features/operations/QualityControlPage").then((m) => ({ default: m.QualityControlPage }))
);
const OrdersPage = lazy(() =>
  import("@/features/operations/OrdersPage").then((m) => ({ default: m.OrdersPage }))
);
const AnalyticsPage = lazy(() =>
  import("@/features/analytics/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage }))
);
const InventoryIntelligencePage = lazy(() =>
  import("@/features/analytics/InventoryIntelligencePage").then((m) => ({
    default: m.InventoryIntelligencePage,
  }))
);
const NotificationsPage = lazy(() =>
  import("@/features/alerts/NotificationsPage").then((m) => ({ default: m.NotificationsPage }))
);
const UsersRolesPage = lazy(() =>
  import("@/features/admin/UsersRolesPage").then((m) => ({ default: m.UsersRolesPage }))
);
const AuditLogsPage = lazy(() =>
  import("@/features/admin/AuditLogsPage").then((m) => ({ default: m.AuditLogsPage }))
);
const SettingsPage = lazy(() =>
  import("@/features/admin/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);
const AccountSecurityPage = lazy(() =>
  import("@/features/auth/AccountSecurityPage").then((m) => ({ default: m.AccountSecurityPage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
      refetchOnWindowFocus: false,
    },
  },
});

const LazyPage: React.FC<{ children: React.ReactNode; errorTitle?: string }> = ({
  children,
  errorTitle,
}) => (
  <ErrorBoundary title={errorTitle}>
    <Suspense fallback={<LoadingState message="Đang tải phân hệ..." />}>{children}</Suspense>
  </ErrorBoundary>
);

export const FeatureRoute: React.FC<{ flag: FeatureFlagKey; children: React.ReactNode }> = ({
  flag,
  children,
}) => (isFeatureEnabled(flag) ? <>{children}</> : <Navigate to="/dashboard" replace />);

export const App: React.FC = () => (
  <ErrorBoundary title="Đã xảy ra lỗi hệ thống SmartWMS 3D">
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <BrowserRouter>
              <Routes>
                <Route path="/login" element={<LoginPage />} />
                <Route path="/forgot-password" element={<ForgotPasswordPage />} />
                <Route path="/reset-password" element={<ResetPasswordPage />} />
                <Route path="/force-change-password" element={<ForceChangePasswordPage />} />
                <Route
                  path="/"
                  element={
                    <ProtectedRoute>
                      <MainLayout />
                    </ProtectedRoute>
                  }
                >
                  <Route index element={<Navigate to="/dashboard" replace />} />
                  <Route
                    path="account/security"
                    element={
                      <ProtectedRoute>
                        <LazyPage><AccountSecurityPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="dashboard"
                    element={
                      <ProtectedRoute permission="dashboard:read">
                        <LazyPage><DashboardPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="digital-twin"
                    element={
                      <ProtectedRoute permission="digital_twin:read">
                        <LazyPage errorTitle="Lỗi hiển thị Bản sao số 3D (WebGL)">
                          <DigitalTwinPage />
                        </LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="products"
                    element={
                      <ProtectedRoute permission="product:read">
                        <LazyPage><ProductsPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="categories"
                    element={<Navigate to="/products?tab=categories" replace />}
                  />
                  <Route
                    path="suppliers"
                    element={
                      <ProtectedRoute permission="supplier:read">
                        <LazyPage><SuppliersPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="warehouses"
                    element={
                      <ProtectedRoute permission="warehouse:read">
                        <LazyPage><WarehousesPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="storage-locations"
                    element={
                      <ProtectedRoute permission="warehouse:read">
                        <LazyPage><StorageLocationsPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="batches"
                    element={
                      <ProtectedRoute permission="batch:read">
                        <LazyPage><BatchesPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="traceability"
                    element={
                      <ProtectedRoute permission="traceability:read">
                        <LazyPage><TraceabilityPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="inventory"
                    element={
                      <ProtectedRoute permission="inventory:read">
                        <LazyPage><InventoryPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="cycle-counts"
                    element={
                      <ProtectedRoute permission="inventory:read">
                        <LazyPage><CycleCountPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="procurement"
                    element={
                      <FeatureRoute flag="FEATURE_PROCUREMENT">
                        <ProtectedRoute permission="procurement:read">
                          <LazyPage><ProcurementPage /></LazyPage>
                        </ProtectedRoute>
                      </FeatureRoute>
                    }
                  />
                  <Route
                    path="workflows"
                    element={
                      <FeatureRoute flag="FEATURE_WORKFLOWS">
                        <ProtectedRoute permission="dashboard:read">
                          <LazyPage><WorkflowsPage /></LazyPage>
                        </ProtectedRoute>
                      </FeatureRoute>
                    }
                  />
                  <Route
                    path="inbound"
                    element={
                      <ProtectedRoute permission="inbound:read">
                        <LazyPage><InboundPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="outbound"
                    element={
                      <ProtectedRoute permission="outbound:read">
                        <LazyPage><OutboundPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="transfers"
                    element={
                      <ProtectedRoute permission="transfer:read">
                        <LazyPage><TransfersPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="quality-control"
                    element={
                      <ProtectedRoute permission="qc:read">
                        <LazyPage><QualityControlPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="orders"
                    element={
                      <FeatureRoute flag="FEATURE_SALES_ORDERS">
                        <ProtectedRoute permission="sales_order:read">
                          <LazyPage><OrdersPage /></LazyPage>
                        </ProtectedRoute>
                      </FeatureRoute>
                    }
                  />
                  <Route
                    path="analytics"
                    element={
                      <ProtectedRoute permission={["report:read", "optimization:read"]}>
                        <LazyPage><AnalyticsPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="intelligence"
                    element={
                      <FeatureRoute flag="FEATURE_INTELLIGENCE">
                        <ProtectedRoute permission="report:read">
                          <LazyPage><InventoryIntelligencePage /></LazyPage>
                        </ProtectedRoute>
                      </FeatureRoute>
                    }
                  />
                  <Route
                    path="notifications"
                    element={
                      <ProtectedRoute permission="alert:read">
                        <LazyPage><NotificationsPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="users"
                    element={
                      <ProtectedRoute permission="user:read">
                        <LazyPage><UsersRolesPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="audit-logs"
                    element={
                      <ProtectedRoute permission="audit:read">
                        <LazyPage><AuditLogsPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                  <Route
                    path="settings"
                    element={
                      <ProtectedRoute permission="settings:read_non_sensitive">
                        <LazyPage><SettingsPage /></LazyPage>
                      </ProtectedRoute>
                    }
                  />
                </Route>
                <Route path="*" element={<Navigate to="/dashboard" replace />} />
              </Routes>
            </BrowserRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>
  </ErrorBoundary>
);
