"use client";

import Link from "next/link";
import { Eye, EyeOff, LoaderCircle, LockKeyhole, Mail } from "lucide-react";
import { useRouter } from "next/navigation";
import type { ComponentProps } from "react";
import { useEffect, useMemo, useState } from "react";

import { clearAuthSession } from "@/app/IFishAgent/lib/auth/auth-storage";
import type {
  ActionMessageResponse,
  ResetPasswordPayload,
  SendResetPasswordCodeResponse,
} from "@/app/IFishAgent/types/auth/auth";

type FormSubmitEvent = Parameters<NonNullable<ComponentProps<"form">["onSubmit"]>>[0];

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const VERIFICATION_CODE_PATTERN = /^\d{6}$/;

export function ResetPasswordFormCard() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [verificationCode, setVerificationCode] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [sendingCode, setSendingCode] = useState(false);
  const [resendCountdown, setResendCountdown] = useState(0);
  const [error, setError] = useState("");
  const [statusMessage, setStatusMessage] = useState("");

  const trimmedEmail = email.trim();
  const trimmedVerificationCode = verificationCode.trim();
  const trimmedNewPassword = newPassword.trim();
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
    const passwordLength = trimmedNewPassword.length;
    const hasValidPassword = passwordLength >= 8 && passwordLength <= 20;

    return isEmailValid && isVerificationCodeValid && hasValidPassword;
  }, [isEmailValid, isVerificationCodeValid, trimmedNewPassword.length]);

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
    if (sendingCode || submitting || resendCountdown > 0) {
      return;
    }

    if (!isEmailValid) {
      setError("Enter a valid email address before sending the code.");
      setStatusMessage("");
      return;
    }

    setSendingCode(true);
    setError("");
    setStatusMessage("");
    setResendCountdown(120);

    try {
      const response = await fetch("/IFishAgent/api/auth/send-reset-password-code", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          email: trimmedEmail,
        }),
      });

      const data = (await response.json()) as SendResetPasswordCodeResponse | { detail?: string };

      if (!response.ok) {
        setError("detail" in data ? data.detail ?? "Failed to send verification code." : "Failed to send verification code.");
        return;
      }

      setStatusMessage("message" in data ? data.message : "Code sent.");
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
    setStatusMessage("");

    try {
      const payload: ResetPasswordPayload = {
        email: trimmedEmail,
        verification_code: trimmedVerificationCode,
        new_password: trimmedNewPassword,
      };

      const response = await fetch("/IFishAgent/api/auth/reset-password", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      const data = (await response.json()) as ActionMessageResponse | { detail?: string };

      if (!response.ok) {
        setError("detail" in data ? data.detail ?? "Failed to reset password." : "Failed to reset password.");
        return;
      }

      setStatusMessage("message" in data ? data.message : "Password reset successfully. Please sign in again.");
      window.setTimeout(() => {
        clearAuthSession();
        router.push("/IFishAgent/login");
        router.refresh();
      }, 1200);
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
          <h1 className="mt-2 text-[38px] font-semibold leading-tight">Reset Password</h1>
          <p className="mt-3 max-w-[380px] text-[16px] leading-7 text-[#52606d]">
            Enter your email, verification code, and a new password.
          </p>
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
        </div>

        <div className="flex flex-col gap-2">
          <label className="text-[17px] font-semibold text-[#151717]">New Password</label>
          <div className="flex h-[56px] items-center rounded-[12px] border-[1.5px] border-[#ecedec] pl-3 transition focus-within:border-[#2d79f3]">
            <LockKeyhole className="h-[18px] w-[18px] text-[#151717]" />
            <input
              type={showPassword ? "text" : "password"}
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              placeholder="Enter 8-20 characters"
              autoComplete="new-password"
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

        {error ? <p className="mt-1 text-[15px] text-[#dc2626]">{error}</p> : null}
        {statusMessage ? <p className="mt-1 text-[15px] text-[#2d79f3]">{statusMessage}</p> : null}

        <button
          type="submit"
          disabled={!canSubmit || submitting}
          className="mt-4 flex h-[58px] w-full items-center justify-center gap-2 rounded-[12px] border-none bg-[#151717] text-[17px] font-semibold text-white transition hover:bg-black disabled:cursor-not-allowed disabled:opacity-60"
        >
          {submitting ? <LoaderCircle className="h-[18px] w-[18px] animate-spin" /> : null}
          Reset Password
        </button>

        <p className="mt-2 text-center text-[17px] text-[#52606d]">
          Remember your password?
          <Link href="/IFishAgent/login" className="ml-[5px] text-[18px] font-semibold text-[#2563eb] transition hover:opacity-80">
            Sign in
          </Link>
        </p>
      </form>
    </div>
  );
}
