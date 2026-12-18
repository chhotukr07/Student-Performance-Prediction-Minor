import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { Layout, PageHeader } from "./components/Layout";
import { Container } from "./components/UI";

const Admin = lazy(() => import("./pages/Admin").then(m => ({ default: m.Admin })));
const About = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.About })));
const Dataset = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.Dataset })));
const EDA = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.EDA })));
const Ethics = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.Ethics })));
const FutureScope = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.FutureScope })));
const Home = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.Home })));
const Methodology = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.Methodology })));
const Models = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.Models })));
const References = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.References })));
const Results = lazy(() => import("./pages/PublicPages").then(m => ({ default: m.Results })));
const History = lazy(() => import("./pages/UserPages").then(m => ({ default: m.History })));
const Login = lazy(() => import("./pages/UserPages").then(m => ({ default: m.Login })));
const Predict = lazy(() => import("./pages/UserPages").then(m => ({ default: m.Predict })));
const Profile = lazy(() => import("./pages/UserPages").then(m => ({ default: m.Profile })));
const Register = lazy(() => import("./pages/UserPages").then(m => ({ default: m.Register })));

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth(); const location = useLocation();
  if (loading) return <div className="route-loading" aria-label="Loading account"><span /></div>;
  if (!user) return <Navigate to="/login" state={{ from: location }} replace />;
  return children;
}
function RequireAdmin({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  if (user?.role !== "admin") return <AccessDenied />;
  return children;
}
function GuestPredict() { return <Container className="guest-predict"><span className="eyebrow">ACCOUNT REQUIRED</span><h1>Please log in to use the predictor</h1><p>Create an account or sign in to generate private estimates and manage your prediction history.</p><div><a className="button" href="/login">Log in</a><a className="button button-outline" href="/register">Register</a></div></Container>; }
function AccessDenied() { return <><PageHeader eyebrow="ACCESS RESTRICTED" title="You don't have permission to view this page." description="This area is restricted to authorised project administrators."/><Container className="denied-actions"><a className="button" href="/">Return home</a></Container></>; }
function Missing() { return <><PageHeader eyebrow="NOT FOUND" title="This page isn't here." description="The link may have changed, or the page may not exist."/><Container className="denied-actions"><a className="button" href="/">Return home</a></Container></>; }
export default function App() {
  const { user } = useAuth();
  return <Suspense fallback={<div className="route-loading" aria-label="Loading page"><span /></div>}><Routes><Route element={<Layout/>}>
    <Route index element={<Home/>}/><Route path="about" element={<About/>}/><Route path="dataset" element={<Dataset/>}/><Route path="eda" element={<EDA/>}/><Route path="methodology" element={<Methodology/>}/><Route path="models" element={<Models/>}/><Route path="results" element={<Results/>}/><Route path="ethics" element={<Ethics/>}/><Route path="future-scope" element={<FutureScope/>}/><Route path="references" element={<References/>}/>
    <Route path="login" element={<Login/>}/><Route path="register" element={<Register/>}/>
    <Route path="predict" element={user?<RequireAuth><Predict/></RequireAuth>:<GuestPredict/>}/>
    <Route path="history" element={<RequireAuth><History/></RequireAuth>}/><Route path="profile" element={<RequireAuth><Profile/></RequireAuth>}/>
    <Route path="admin" element={<RequireAuth><RequireAdmin><Admin/></RequireAdmin></RequireAuth>}/>
    <Route path="*" element={<Missing/>}/>
  </Route></Routes></Suspense>;
}
