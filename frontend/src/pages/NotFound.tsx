import { useLocation } from "react-router-dom";
import { useEffect } from "react";

const NotFound = () => {
  const location = useLocation();

  useEffect(() => {
    console.error("404 Error: User attempted to access non-existent route:", location.pathname);
  }, [location.pathname]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-examai-outer" style={{ minHeight: "100vh" }}>
      <div className="text-center text-examai-black">
        <h1 className="mb-4 text-4xl font-bold">404</h1>
        <p className="mb-4 text-xl text-examai-muted">Oops! Page not found</p>
        <a href="/login" className="text-examai-orange underline hover:opacity-90">Go to Login</a>
      </div>
    </div>
  );
};

export default NotFound;
