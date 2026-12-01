import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Button, Card, Input, Select, toast } from "@/components/ui";
import { api, ApiError, login } from "@/lib/api";
import type { City } from "@/types";

export const passwordRule = z.string().min(8, "At least 8 characters")
  .refine((p) => /[A-Za-z]/.test(p) && /\d/.test(p), "Use letters and at least one number");

const base = z.object({
  full_name: z.string().min(2, "Enter your full name"),
  email: z.string().email("Enter a valid email"),
  mobile: z.string().optional(),
  city: z.string().optional(),
  password: passwordRule,
  confirm_password: z.string(),
  accept_terms: z.literal(true, { error: "Please accept the terms to continue" }),
  marketing_consent: z.boolean().optional(),
});
const schema = base.refine((v) => v.password === v.confirm_password, { path: ["confirm_password"], message: "Passwords do not match" });
type Form = z.infer<typeof schema>;

export default function Register() {
  const nav = useNavigate();
  const [error, setError] = useState("");
  const cities = useQuery({ queryKey: ["cities"], queryFn: () => api<City[]>("/locations/cities/") });
  const { register, handleSubmit, setError: setFieldError, formState: { errors, isSubmitting } } = useForm<Form>({ resolver: zodResolver(schema) });

  const onSubmit = handleSubmit(async (v) => {
    setError("");
    try {
      await api("/auth/register/", { method: "POST", body: { ...v, city: v.city || undefined } });
      await login(v.email, v.password);
      toast.success("Welcome to Fodee!");
      nav("/", { replace: true });
    } catch (e) {
      if (e instanceof ApiError && e.fields) {
        for (const [k, msg] of Object.entries(e.fields)) if (k in base.shape) setFieldError(k as keyof Form, { message: msg });
      }
      setError(e instanceof Error ? e.message : "Could not create your account.");
    }
  });

  return (
    <div className="mx-auto max-w-md">
      <Card>
        <h1 className="mb-1 text-2xl">Create your account</h1>
        <p className="mb-4 text-sm text-muted">Students: verify later to unlock extra discounts.</p>
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          <Input label="Full name" autoComplete="name" error={errors.full_name?.message} {...register("full_name")} />
          <Input label="Email" type="email" autoComplete="email" error={errors.email?.message} {...register("email")} />
          <Input label="Mobile (optional)" type="tel" autoComplete="tel" {...register("mobile")} />
          <Select label="City" {...register("city")}>
            <option value="">Select your city</option>
            {cities.data?.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
          </Select>
          <Input label="Password" type="password" autoComplete="new-password" hint="8+ characters with a number" error={errors.password?.message} {...register("password")} />
          <Input label="Confirm password" type="password" autoComplete="new-password" error={errors.confirm_password?.message} {...register("confirm_password")} />
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1 h-4 w-4" {...register("accept_terms")} /> I accept the terms and conditions</label>
          {errors.accept_terms && <p role="alert" className="field-error">{errors.accept_terms.message}</p>}
          <label className="flex items-start gap-2 text-sm text-muted"><input type="checkbox" className="mt-1 h-4 w-4" {...register("marketing_consent")} /> Send me offers and food news (optional)</label>
          {error && <p role="alert" className="field-error">{error}</p>}
          <Button type="submit" className="w-full" loading={isSubmitting}>Sign up</Button>
        </form>
        <p className="mt-4 text-center text-sm text-muted">Have an account? <Link to="/login" className="font-semibold text-brand-strong">Log in</Link></p>
      </Card>
    </div>
  );
}
