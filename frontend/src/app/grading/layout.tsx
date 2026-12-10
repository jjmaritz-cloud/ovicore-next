import type { ReactNode } from "react";
import "./grading.css";

// Each page uses the shared master shell, including its sidebar.
export default function GradingLayout({children}:{children:ReactNode}) {
  return <>{children}</>;
}
