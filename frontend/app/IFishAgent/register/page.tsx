import { AuthFormCard } from "@/app/IFishAgent/shared/ui/AuthFormCard";

export default function RegisterPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[radial-gradient(circle_at_top,rgba(124,156,255,0.18),transparent_25%),linear-gradient(180deg,#0d1117_0%,#090c12_100%)] px-6 py-10">
      <AuthFormCard mode="register" />
    </main>
  );
}
