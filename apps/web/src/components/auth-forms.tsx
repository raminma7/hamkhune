"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { TextArea } from "@/components/kit";
import { Alert } from "@/components/states";
import { rememberLocale } from "@/components/switches";
import { Button, ButtonLink, Field } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError, type User } from "@/lib/api";
import { errorText, passwordProblem } from "@/lib/errors";
import { safeNext } from "@/lib/nav";

function useForm() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, setError, run };
}

function fieldError(error: unknown, field: string, t: (k: string) => string): string | undefined {
  if (error instanceof ApiError && error.field === field) {
    return error.code === "invalid_input" ? t(`field.invalid.${field}`) : errorText(error, t);
  }
  return undefined;
}

function formError(error: unknown, t: (k: string) => string, fields: string[]): string | null {
  if (!error) return null;
  if (error instanceof ApiError && error.field && fields.includes(error.field)) return null;
  return errorText(error, t);
}

/** After signing in, the account's language wins: it is remembered on this device and the next page opens in it. */
function goSignedIn(router: ReturnType<typeof useRouter>, user: User, next: string | null) {
  rememberLocale(user.locale);
  if (!user.is_verified) router.push(`/${user.locale}/verify-email?email=${encodeURIComponent(user.email)}`);
  else if (user.mfa_pending) router.push(`/${user.locale}/sign-in/code${next ? `?next=${encodeURIComponent(next)}` : ""}`);
  else router.push(safeNext(next, user.locale));
  router.refresh();
}

export function SignInForm() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const q = useSearchParams();
  const f = useForm();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    void f.run(async () => {
      const user = await api.post<User>("/auth/login", { email: data.get("email"), password: data.get("password") });
      goSignedIn(router, user, q.get("next"));
    });
  };
  const msg = formError(f.error, t, ["email"]);
  return (
    <>
      <h1>{t("auth.signIn.title")}</h1>
      <p className="hk-lede">{t("auth.signIn.lede")}</p>
      {q.get("suspended") ? (
        <Alert tone="danger">
          {t("errors.account_suspended")} <Link href={`/${locale}/appeal`}>{t("appeals.account.link")}</Link>
        </Alert>
      ) : null}
      {q.get("reset") ? <Alert tone="success">{t("auth.reset.done")}</Alert> : null}
      {msg ? <Alert tone="danger">{msg}</Alert> : null}
      <form className="hk-form" onSubmit={submit} noValidate>
        <Field label={t("field.email")} name="email" type="email" autoComplete="email" dir="ltr" required error={fieldError(f.error, "email", t)} />
        <Field label={t("field.password")} name="password" type="password" autoComplete="current-password" dir="ltr" required />
        <Button type="submit" size="lg" block busy={f.busy}>
          {t("auth.signIn.submit")}
        </Button>
      </form>
      <div className="hk-form-foot">
        <Link href={`/${locale}/forgot-password`}>{t("auth.signIn.forgot")}</Link>
        <span>
          {t("auth.signIn.noAccount")} <Link href={`/${locale}/sign-up`}>{t("auth.signIn.join")}</Link>
        </span>
      </div>
    </>
  );
}

export function SignUpForm() {
  const { t, locale } = useI18n();
  const router = useRouter();
  // An invitation code from a member's referral link (?ref=); the server ignores unknown codes.
  const raw = useSearchParams().get("ref") ?? "";
  const ref = /^[A-Za-z0-9_-]{4,16}$/.test(raw) ? raw : undefined;
  const f = useForm();
  const [pwProblem, setPwProblem] = useState<string | null>(null);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const password = String(data.get("password") ?? "");
    const problem = passwordProblem(password);
    setPwProblem(problem);
    if (problem) return;
    const email = String(data.get("email") ?? "").trim();
    void f.run(async () => {
      await api.post("/auth/register", { display_name: data.get("display_name"), email, password, locale, ref });
      rememberLocale(locale);
      router.push(`/${locale}/verify-email?email=${encodeURIComponent(email)}&sent=1`);
    });
  };
  const msg = formError(f.error, t, ["email", "display_name", "password"]);
  return (
    <>
      <h1>{t("auth.signUp.title")}</h1>
      <p className="hk-lede">{t("auth.signUp.lede")}</p>
      {msg ? <Alert tone="danger">{msg}</Alert> : null}
      <form className="hk-form" onSubmit={submit} noValidate>
        <Field label={t("field.displayName")} name="display_name" autoComplete="name" required maxLength={80} error={fieldError(f.error, "display_name", t)} />
        <Field label={t("field.email")} name="email" type="email" autoComplete="email" dir="ltr" required error={fieldError(f.error, "email", t)} />
        <Field
          label={t("field.password")}
          name="password"
          type="password"
          autoComplete="new-password"
          dir="ltr"
          required
          help={t("password.rule")}
          error={pwProblem ? t(`password.rule.${pwProblem}`) : fieldError(f.error, "password", t)}
        />
        <Button type="submit" size="lg" block busy={f.busy}>
          {t("auth.signUp.submit")}
        </Button>
        <p className="hk-help">{t("auth.signUp.languageNote")}</p>
      </form>
      <div className="hk-form-foot">
        <span>
          {t("auth.signUp.haveAccount")} <Link href={`/${locale}/sign-in`}>{t("chrome.signIn")}</Link>
        </span>
      </div>
    </>
  );
}

/** With ?token=…: confirms the address and signs in. Without: "check your inbox" and a resend button. */
export function VerifyEmail() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const q = useSearchParams();
  const token = q.get("token");
  const email = q.get("email") ?? "";
  const f = useForm();
  const [resent, setResent] = useState(false);
  const started = useRef(false);

  useEffect(() => {
    if (!token || started.current) return;
    started.current = true;
    void f.run(async () => {
      const user = await api.post<User>("/auth/verify-email", { token });
      goSignedIn(router, user, null);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  if (token) {
    return (
      <>
        <h1>{t("auth.verify.checking")}</h1>
        {f.error ? (
          <>
            <Alert tone="danger">{errorText(f.error, t)}</Alert>
            <ButtonLink href={`/${locale}/sign-in`} variant="secondary">
              {t("chrome.signIn")}
            </ButtonLink>
          </>
        ) : (
          <p className="hk-lede" aria-live="polite">
            {t("common.loading")}
          </p>
        )}
      </>
    );
  }

  const resend = () =>
    f.run(async () => {
      await api.post("/auth/resend-verification", { email });
      setResent(true);
    });
  return (
    <>
      <h1>{t("auth.verify.title")}</h1>
      <p className="hk-lede">
        {email ? t("auth.verify.sentTo", { email: "⁨" + email + "⁩" }) : t("auth.verify.sentGeneric")}
      </p>
      {resent ? <Alert tone="success">{t("auth.verify.resent")}</Alert> : null}
      {f.error ? <Alert tone="danger">{errorText(f.error, t)}</Alert> : null}
      {email ? (
        <Button variant="secondary" onClick={resend} busy={f.busy} icon="bell">
          {t("auth.verify.resend")}
        </Button>
      ) : null}
      <div className="hk-form-foot">
        <Link href={`/${locale}/sign-in`}>{t("chrome.signIn")}</Link>
      </div>
    </>
  );
}

export function ForgotPasswordForm() {
  const { t, locale } = useI18n();
  const f = useForm();
  const [sent, setSent] = useState(false);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    void f.run(async () => {
      await api.post("/auth/forgot-password", { email: data.get("email") });
      setSent(true);
    });
  };
  return (
    <>
      <h1>{t("auth.forgot.title")}</h1>
      <p className="hk-lede">{t("auth.forgot.lede")}</p>
      {sent ? <Alert tone="success">{t("auth.forgot.sent")}</Alert> : null}
      {f.error ? <Alert tone="danger">{f.error instanceof ApiError && f.error.field === "email" ? t("field.invalid.email") : errorText(f.error, t)}</Alert> : null}
      <form className="hk-form" onSubmit={submit} noValidate>
        <Field label={t("field.email")} name="email" type="email" autoComplete="email" dir="ltr" required />
        <Button type="submit" size="lg" block busy={f.busy}>
          {t("auth.forgot.submit")}
        </Button>
      </form>
      <div className="hk-form-foot">
        <Link href={`/${locale}/sign-in`}>{t("auth.forgot.back")}</Link>
      </div>
    </>
  );
}

export function ResetPasswordForm() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const f = useForm();
  const [problem, setProblem] = useState<string | null>(null);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const password = String(data.get("password") ?? "");
    const p = passwordProblem(password) ?? (password !== data.get("confirm") ? "mismatch" : null);
    setProblem(p);
    if (p) return;
    void f.run(async () => {
      await api.post("/auth/reset-password", { token, password });
      router.push(`/${locale}/sign-in?reset=1`);
    });
  };
  if (!token) {
    return (
      <>
        <h1>{t("auth.reset.title")}</h1>
        <Alert tone="danger">{t("errors.invalid_token")}</Alert>
        <ButtonLink href={`/${locale}/forgot-password`} variant="secondary">
          {t("auth.reset.again")}
        </ButtonLink>
      </>
    );
  }
  const expired = f.error instanceof ApiError && (f.error.code === "invalid_token" || f.error.code === "expired_token");
  return (
    <>
      <h1>{t("auth.reset.title")}</h1>
      <p className="hk-lede">{t("auth.reset.lede")}</p>
      {f.error && !(f.error instanceof ApiError && f.error.field === "password") ? <Alert tone="danger">{errorText(f.error, t)}</Alert> : null}
      {expired ? (
        <ButtonLink href={`/${locale}/forgot-password`} variant="secondary">
          {t("auth.reset.again")}
        </ButtonLink>
      ) : null}
      <form className="hk-form" onSubmit={submit} noValidate>
        <Field
          label={t("field.newPassword")}
          name="password"
          type="password"
          autoComplete="new-password"
          dir="ltr"
          required
          help={t("password.rule")}
          error={problem && problem !== "mismatch" ? t(`password.rule.${problem}`) : undefined}
        />
        <Field
          label={t("field.confirmPassword")}
          name="confirm"
          type="password"
          autoComplete="new-password"
          dir="ltr"
          required
          error={problem === "mismatch" ? t("password.mismatch") : undefined}
        />
        <Button type="submit" size="lg" block busy={f.busy}>
          {t("auth.reset.submit")}
        </Button>
      </form>
    </>
  );
}

export function ConfirmEmailChange() {
  const { t, locale } = useI18n();
  const token = useSearchParams().get("token");
  const f = useForm();
  const [done, setDone] = useState<User | null>(null);
  const started = useRef(false);
  useEffect(() => {
    if (!token || started.current) return;
    started.current = true;
    void f.run(async () => setDone(await api.post<User>("/auth/confirm-email-change", { token })));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);
  return (
    <>
      <h1>{t("auth.confirmEmail.title")}</h1>
      {!token ? <Alert tone="danger">{t("errors.invalid_token")}</Alert> : null}
      {f.error ? <Alert tone="danger">{errorText(f.error, t)}</Alert> : null}
      {done ? <Alert tone="success">{t("auth.confirmEmail.done", { email: "⁨" + done.email + "⁩" })}</Alert> : null}
      {token && !done && !f.error ? <p className="hk-lede">{t("common.loading")}</p> : null}
      <ButtonLink href={`/${locale}/account`} variant="secondary">
        {t("chrome.myAccount")}
      </ButtonLink>
    </>
  );
}

/** The second step of an administrator's sign-in: the six-digit code emailed to the account's address. */
export function SignInCodeForm() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const q = useSearchParams();
  const f = useForm();
  const [sent, setSent] = useState(false);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    void f.run(async () => {
      const user = await api.post<User>("/auth/mfa/verify", { code: String(data.get("code") ?? ""), purpose: "sign_in" });
      goSignedIn(router, user, q.get("next"));
    });
  };
  const resend = () =>
    void f.run(async () => {
      await api.post("/auth/mfa/send", { purpose: "sign_in" });
      setSent(true);
    });
  const msg = f.error instanceof ApiError && f.error.code === "mfa_not_needed" ? null : formError(f.error, t, []);
  if (f.error instanceof ApiError && f.error.code === "mfa_not_needed") router.replace(safeNext(q.get("next"), locale));
  return (
    <>
      <h1>{t("auth.code.title")}</h1>
      <p className="hk-lede">{t("auth.code.lede")}</p>
      {sent ? <Alert tone="success">{t("auth.code.resent")}</Alert> : null}
      {msg ? <Alert tone="danger">{msg}</Alert> : null}
      <form className="hk-form" onSubmit={submit} noValidate>
        <Field
          label={t("auth.code.field")}
          name="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          dir="ltr"
          required
          maxLength={8}
          help={t("auth.code.help")}
        />
        <Button type="submit" size="lg" block busy={f.busy}>
          {t("auth.code.submit")}
        </Button>
      </form>
      <div className="hk-form-foot">
        <Button variant="ghost" size="sm" onClick={resend} disabled={f.busy}>
          {t("auth.code.resend")}
        </Button>
      </div>
    </>
  );
}

/** A suspended account can't sign in; it asks for another look with its email and password. */
export function AccountAppealForm() {
  const { t, locale } = useI18n();
  const f = useForm();
  const [done, setDone] = useState(false);
  const [message, setMessage] = useState("");
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    void f.run(async () => {
      await api.post("/auth/appeal", { email: data.get("email"), password: data.get("password"), message });
      setDone(true);
    });
  };
  const msg = formError(f.error, t, ["email", "message"]);
  if (done)
    return (
      <>
        <h1>{t("appeals.account.title")}</h1>
        <Alert tone="success">{t("appeals.account.sent")}</Alert>
        <div className="hk-form-foot">
          <Link href={`/${locale}`}>{t("appeals.account.home")}</Link>
        </div>
      </>
    );
  return (
    <>
      <h1>{t("appeals.account.title")}</h1>
      <p className="hk-lede">{t("appeals.account.lede")}</p>
      {msg ? <Alert tone="danger">{msg}</Alert> : null}
      <form className="hk-form" onSubmit={submit} noValidate>
        <Field label={t("field.email")} name="email" type="email" autoComplete="email" dir="ltr" required error={fieldError(f.error, "email", t)} />
        <Field label={t("field.password")} name="password" type="password" autoComplete="current-password" dir="ltr" required />
        <TextArea label={t("appeals.message")} value={message} onChange={setMessage} maxLength={2000} required error={fieldError(f.error, "message", t)} />
        <p className="hk-help">{t("appeals.messageHelp")}</p>
        <Button type="submit" size="lg" block busy={f.busy}>
          {t("appeals.submit")}
        </Button>
      </form>
    </>
  );
}
