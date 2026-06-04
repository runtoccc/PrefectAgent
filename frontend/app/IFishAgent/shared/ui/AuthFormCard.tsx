"use client";

import Link from "next/link";
import { Eye, EyeOff, LoaderCircle, LockKeyhole, Mail } from "lucide-react";
import { useRouter } from "next/navigation";
import type { ComponentProps } from "react";
import { useEffect, useMemo, useState } from "react";

import { saveAuthSession } from "@/app/IFishAgent/lib/auth/auth-storage";
import type {
  AuthResponse,
  LoginPayload,
  RegisterPayload,
  SendRegisterCodeResponse,
} from "@/app/IFishAgent/types/auth/auth";

type AuthFormCardProps = {
  mode: "login" | "register";
};

type FormSubmitEvent = Parameters<NonNullable<ComponentProps<"form">["onSubmit"]>>[0];

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const VERIFICATION_CODE_PATTERN = /^\d{6}$/;

export function AuthFormCard({ mode }: AuthFormCardProps) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [verificationCode, setVerificationCode] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [sendingCode, setSendingCode] = useState(false);
  const [resendCountdown, setResendCountdown] = useState(0);
  const [error, setError] = useState("");
  const [sendCodeMessage, setSendCodeMessage] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const isLogin = mode === "login";
  const isRegister = mode === "register";
  const submitLabel = isLogin ? "Sign In" : "Create Account";
  const apiUrl = isLogin ? "/IFishAgent/api/auth/login" : "/IFishAgent/api/auth/register";
  const title = isLogin ? "Welcome Back" : "Create Account";
  const description = isLogin
    ? "Email sign in only."
    : "Email sign up only. Gmail is supported.";
  const switchHref = isLogin ? "/IFishAgent/register" : "/IFishAgent/login";
  const trimmedEmail = email.trim();
  const trimmedPassword = password.trim();
  const trimmedVerificationCode = verificationCode.trim();
  const isEmailValid = EMAIL_PATTERN.test(trimmedEmail);
  const isVerificationCodeValid = VERIFICATION_CODE_PATTERN.test(trimmedVerificationCode);

  useEffect(() => {
    if (resendCountdown <= 0) {
      return;
    }

    const timer = window.setInterval(() => {
      setResendCountdown((current) => {
        if (current <= 1) {
          window.clearInterval(timer);
          return 0;
        }

        return current - 1;
      });
    }, 1000);

    return () => window.clearInterval(timer);
  }, [resendCountdown]);

  const canSubmit = useMemo(() => {
    const passwordLength = trimmedPassword.length;
    const hasValidPassword = passwordLength >= 8 && passwordLength <= 20;

    if (isLogin) {
      return isEmailValid && hasValidPassword;
    }

    return isEmailValid && hasValidPassword && isVerificationCodeValid;
  }, [isEmailValid, isLogin, isVerificationCodeValid, trimmedPassword.length]);

  const sendCodeLabel = useMemo(() => {
    if (sendingCode) {
      return "Sending...";
    }

    if (resendCountdown > 0) {
      return `${resendCountdown}s`;
    }

    return "Send Code";
  }, [resendCountdown, sendingCode]);

  async function handleSendCode() {
    if (!isRegister || sendingCode || submitting || resendCountdown > 0) {
      return;
    }

    if (!isEmailValid) {
      setError("Enter a valid email address before sending the code.");
      setSendCodeMessage("");
      return;
    }

    setSendingCode(true);
    setError("");
    setSendCodeMessage("");
    setResendCountdown(120);

    try {
      const response = await fetch("/IFishAgent/api/auth/send-register-code", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          email: trimmedEmail,
        }),
      });

      const data = (await response.json()) as SendRegisterCodeResponse | { detail?: string };

      if (!response.ok) {
        setError("detail" in data ? data.detail ?? "Failed to send verification code." : "Failed to send verification code.");
        return;
      }

      setSendCodeMessage("message" in data ? data.message : "Code sent.");
    } catch {
      setError("Network request failed. Please try again later.");
    } finally {
      setSendingCode(false);
    }
  }

  async function handleSubmit(event: FormSubmitEvent) {
    event.preventDefault();

    if (!canSubmit || submitting) {
      return;
    }

    setSubmitting(true);
    setError("");

    try {
      const payload: LoginPayload | RegisterPayload = isLogin
        ? {
            email: trimmedEmail,
            password: trimmedPassword,
          }
        : {
            email: trimmedEmail,
            password: trimmedPassword,
            verification_code: trimmedVerificationCode,
          };

      const response = await fetch(apiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      const data = (await response.json()) as AuthResponse | { detail?: string };

      if (!response.ok) {
        setError("detail" in data ? data.detail ?? "Request failed." : "Request failed.");
        return;
      }

      saveAuthSession(data as AuthResponse);
      router.push("/IFishAgent/chat");
      router.refresh();
    } catch {
      setError("Network request failed. Please try again later.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="w-full max-w-[520px] rounded-[24px] bg-white p-[38px] font-sans text-[#151717] shadow-[0_28px_80px_rgba(0,0,0,0.26)]">
      <form className="flex flex-col gap-4" onSubmit={handleSubmit}>
        <div>
          <p className="text-base font-medium text-[#2d79f3]">IFishAgent</p>
          <h1 className="mt-2 text-[38px] font-semibold leading-tight">{title}</h1>
          <p className="mt-3 max-w-[380px] text-[16px] leading-7 text-[#52606d]">{description}</p>
        </div>

        <div className="mt-2 flex flex-col gap-2">
          <label className="text-[17px] font-semibold text-[#151717]">Email</label>
          <div className="flex h-[56px] items-center rounded-[12px] border-[1.5px] border-[#ecedec] pl-3 transition focus-within:border-[#2d79f3]">
            <Mail className="h-[18px] w-[18px] text-[#151717]" />
            <input
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="Enter your email"
              autoComplete="email"
              className="ml-3 h-full w-full rounded-[12px] border-none bg-transparent pr-4 text-[16px] outline-none placeholder:text-[#7f8b96]"
            />
          </div>
        </div>

        <div className="flex flex-col gap-2">
          <label className="text-[17px] font-semibold text-[#151717]">Password</label>
          <div className="flex h-[56px] items-center rounded-[12px] border-[1.5px] border-[#ecedec] pl-3 transition focus-within:border-[#2d79f3]">
            <LockKeyhole className="h-[18px] w-[18px] text-[#151717]" />
            <input
              type={showPassword ? "text" : "password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Enter 8-20 characters"
              autoComplete={isLogin ? "current-password" : "new-password"}
              className="ml-3 h-full w-full rounded-[12px] border-none bg-transparent pr-2 text-[16px] outline-none placeholder:text-[#7f8b96]"
            />
            <button
              type="button"
              onClick={() => setShowPassword((current) => !current)}
              className="mr-3 flex h-8 w-8 items-center justify-center rounded-full text-[#52606d] transition hover:bg-[#eef4ff] hover:text-[#2563eb]"
              aria-label={showPassword ? "Hide password" : "Show password"}
            >
              {showPassword ? <EyeOff className="h-[18px] w-[18px]" /> : <Eye className="h-[18px] w-[18px]" />}
            </button>
          </div>
        </div>

        {isLogin ? (
          <div className="-mt-1 flex items-center justify-end">
            <Link href="/IFishAgent/reset-password" className="text-[16px] font-medium text-[#2563eb] transition hover:opacity-80">
              Forgot password?
            </Link>
          </div>
        ) : null}

        {isRegister ? (
          <div className="flex flex-col gap-2">
            <label className="text-[17px] font-semibold text-[#151717]">Verification Code</label>
            <div className="flex gap-2">
              <div className="flex h-[56px] flex-1 items-center rounded-[12px] border-[1.5px] border-[#ecedec] pl-3 transition focus-within:border-[#2d79f3]">
                <Mail className="h-[18px] w-[18px] text-[#151717]" />
                <input
                  type="text"
                  inputMode="numeric"
                  pattern="\d{6}"
                  maxLength={6}
                  value={verificationCode}
                  onChange={(event) => setVerificationCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
                  placeholder="Enter 6-digit code"
                  className="ml-3 h-full w-full rounded-[12px] border-none bg-transparent pr-4 text-[16px] outline-none placeholder:text-[#7f8b96]"
                />
              </div>
              <button
                type="button"
                onClick={handleSendCode}
                disabled={!isEmailValid || sendingCode || submitting || resendCountdown > 0}
                className="h-[56px] min-w-[132px] rounded-[12px] border border-[#d6e4ff] bg-[#eef4ff] px-5 text-[15px] font-semibold text-[#2d79f3] transition hover:bg-[#e3edff] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {sendCodeLabel}
              </button>
            </div>
            {sendCodeMessage ? <p className="text-sm text-[#2d79f3]">{sendCodeMessage}</p> : null}
          </div>
        ) : null}

        {error ? <p className="mt-1 text-[15px] text-[#dc2626]">{error}</p> : null}

        <button
          type="submit"
          disabled={!canSubmit || submitting}
          className="mt-4 flex h-[58px] w-full items-center justify-center gap-2 rounded-[12px] border-none bg-[#151717] text-[17px] font-semibold text-white transition hover:bg-black disabled:cursor-not-allowed disabled:opacity-60"
        >
          {submitting ? <LoaderCircle className="h-[18px] w-[18px] animate-spin" /> : null}
          {submitLabel}
        </button>

        <p className="mt-2 text-center text-[17px] text-[#52606d]">
          {isLogin ? "Don't have an account?" : "Already have an account?"}
          <Link
            href={switchHref}
            className="ml-[5px] text-[18px] font-semibold text-[#2563eb] transition hover:opacity-80"
          >
            {isLogin ? "Sign up" : "Sign in"}
          </Link>
        </p>
      </form>
    </div>
  );
}
