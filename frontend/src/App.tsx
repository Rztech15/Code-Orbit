import type { ReactNode } from "react";

import { Shell } from "./components/Shell.tsx";
import { Loading } from "./components/ui.tsx";
import { ForgotPassword, Login, Register, ResetPassword, VerifyEmail } from "./pages/auth.tsx";
import { Catalog } from "./pages/Catalog.tsx";
import { CourseDetail } from "./pages/CourseDetail.tsx";
import { Dashboard } from "./pages/Dashboard.tsx";
import { Landing } from "./pages/Landing.tsx";
import { LessonPage } from "./pages/Lesson.tsx";
import { Pricing } from "./pages/Pricing.tsx";
import { AdminOnly, AdminOverview, AdminPayments } from "./pages/Admin.tsx";
import { AdminCourse, AdminCourseList, AdminLessonEditor } from "./pages/AdminCourses.tsx";
import { MyCertificates, VerifyPage } from "./pages/Certificates.tsx";
import { ProjectList, ProjectPage } from "./pages/Projects.tsx";
import { AdminPlans } from "./pages/AdminPlans.tsx";
import { NotFound } from "./pages/Misc.tsx";
import { AttemptPage, QuizPage } from "./pages/Quiz.tsx";
import { useAuth } from "./lib/auth.tsx";
import { Routes, useLocation, useNavigate } from "./lib/router.tsx";
import { useEffect } from "react";

/** Only a convenience: the server decides what a person may do. */
function RequireAuth({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  const navigate = useNavigate();
  const { path, search } = useLocation();
  useEffect(() => {
    if (status === "anon") navigate(`/login?next=${encodeURIComponent(path + search)}`, { replace: true });
  }, [status, navigate, path, search]);
  return status === "authed" ? <>{children}</> : <Loading rows={2} />;
}

function GuestOnly({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  const navigate = useNavigate();
  useEffect(() => {
    if (status === "authed") navigate("/dashboard", { replace: true });
  }, [status, navigate]);
  return status === "anon" ? <>{children}</> : <Loading rows={2} />;
}

export function App() {
  return (
    <Shell>
      <Routes
        notFound={<NotFound />}
        routes={[
          { path: "/", render: () => <Landing /> },
          { path: "/courses", render: () => <Catalog /> },
          { path: "/courses/:slug", render: (p) => <CourseDetail slug={p.slug ?? ""} key={p.slug} /> },
          { path: "/login", render: () => <GuestOnly><Login /></GuestOnly> },
          { path: "/register", render: () => <GuestOnly><Register /></GuestOnly> },
          { path: "/forgot-password", render: () => <ForgotPassword /> },
          { path: "/reset-password", render: () => <ResetPassword /> },
          { path: "/verify-email", render: () => <VerifyEmail /> },
          { path: "/dashboard", render: () => <RequireAuth><Dashboard /></RequireAuth> },
          { path: "/admin", render: () => <RequireAuth><AdminOnly><AdminOverview /></AdminOnly></RequireAuth> },
          { path: "/admin/payments", render: () => <RequireAuth><AdminOnly><AdminPayments /></AdminOnly></RequireAuth> },
          { path: "/admin/courses", render: () => <RequireAuth><AdminOnly staff><AdminCourseList /></AdminOnly></RequireAuth> },
          { path: "/admin/courses/:id", render: (p) => <RequireAuth><AdminOnly staff><AdminCourse id={p.id ?? ""} key={p.id} /></AdminOnly></RequireAuth> },
          { path: "/admin/lessons/:id", render: (p) => <RequireAuth><AdminOnly staff><AdminLessonEditor id={p.id ?? ""} key={p.id} /></AdminOnly></RequireAuth> },
          { path: "/projects", render: () => <RequireAuth><ProjectList /></RequireAuth> },
          { path: "/projects/:slug", render: (p) => <RequireAuth><ProjectPage slug={p.slug ?? ""} key={p.slug} /></RequireAuth> },
          { path: "/certificates", render: () => <RequireAuth><MyCertificates /></RequireAuth> },
          { path: "/verify", render: () => <VerifyPage /> },
          { path: "/verify/:code", render: (p) => <VerifyPage code={p.code} key={p.code} /> },
          { path: "/admin/plans", render: () => <RequireAuth><AdminOnly><AdminPlans /></AdminOnly></RequireAuth> },
          { path: "/premium", render: () => <Pricing /> },
          { path: "/quizzes/:id", render: (p) => <RequireAuth><QuizPage id={p.id ?? ""} key={p.id} /></RequireAuth> },
          { path: "/attempts/:id", render: (p) => <RequireAuth><AttemptPage id={p.id ?? ""} key={p.id} /></RequireAuth> },
          { path: "/lessons/:id", render: (p) => <RequireAuth><LessonPage id={p.id ?? ""} key={p.id} /></RequireAuth> },
        ]}
      />
    </Shell>
  );
}
