import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Button, Card, Input } from "@/components/ui";
import { homeFor, login } from "@/lib/api";

const schema = z.object({ email: z.string().email("Enter a valid email"), password: z.string().min(1, "Enter your password") });
type Form = z.infer<typeof schema>;

export default function Login() {
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const [error, setError] = useState("");
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Form>({ resolver: zodResolver(schema) });

  const onSubmit = handleSubmit(async (v) => {
    setError("");
    try {
      const me = await login(v.email, v.password);
      nav(loc.state?.from ?? homeFor(me.role), { replace: true });
    } catch (e) {
      setError(e instanceof Error && (e as { status?: number }).status === 401 ? "Incorrect email or password." : e instanceof Error ? e.message : "Could not log in.");
    }
  });

  return (
    <div className="mx-auto max-w-md">
      <Card>
        <h1 className="mb-4 text-2xl">Welcome back</h1>
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <Input label="Email" type="email" autoComplete="email" error={errors.email?.message} {...register("email")} />
          <Input label="Password" type="password" autoComplete="current-password" error={errors.password?.message} {...register("password")} />
          {error && <p role="alert" className="field-error">{error}</p>}
          <Button type="submit" className="w-full" loading={isSubmitting}>Log in</Button>
          <p className="text-center text-sm"><Link to="/forgot-password" className="font-semibold text-brand-strong">Forgot password?</Link></p>
        </form>
        <p className="mt-4 text-center text-sm text-muted">New to Fodee? <Link to="/register" className="font-semibold text-brand-strong">Create an account</Link></p>
      </Card>
    </div>
  );
}
