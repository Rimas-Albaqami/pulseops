import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Navigate, Outlet, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { Layout } from "./components/Layout";
import { Loading, Title } from "./components/ui";
import "./index.css";
import { Account, ConfirmEmail } from "./pages/Account";
import { IncidentPage, Incidents } from "./pages/Incidents";
import { Service } from "./pages/Service";
import { EditService, NewService } from "./pages/ServiceForm";
import { Services } from "./pages/Services";
import { SignIn } from "./pages/SignIn";
import { Status } from "./pages/Status";

/** A convenience only. The real protection is the API checking every request. */
function RequireAuth() {
  const { user, loading } = useAuth();
  if (loading)
    return (
      <div className="p-8">
        <Loading />
      </div>
    );
  return user ? <Outlet /> : <Navigate to="/login" replace />;
}

function NotFound() {
  return (
    <>
      <Title>This page does not exist</Title>
      <Link to="/" className="font-semibold text-petrol underline">
        Go to your services
      </Link>
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<SignIn key="login" mode="login" />} />
          <Route path="/register" element={<SignIn key="register" mode="register" />} />
          <Route path="/confirm" element={<ConfirmEmail />} />
          <Route path="/status/:slug" element={<Status />} />
          <Route element={<RequireAuth />}>
            <Route element={<Layout />}>
              <Route index element={<Services />} />
              <Route path="services/new" element={<NewService />} />
              <Route path="services/:id" element={<Service />} />
              <Route path="services/:id/edit" element={<EditService />} />
              <Route path="incidents" element={<Incidents />} />
              <Route path="incidents/:id" element={<IncidentPage />} />
              <Route path="account" element={<Account />} />
              <Route path="*" element={<NotFound />} />
            </Route>
          </Route>
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
);
