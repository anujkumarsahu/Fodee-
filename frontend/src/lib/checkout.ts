import type { Payment } from "@/types";

/** Hosts we will send the browser to or load checkout code from. Anything else from the API is ignored. */
const REDIRECT_HOSTS = ["checkout.stripe.com"];
const SCRIPT_URLS = ["https://checkout.razorpay.com/v1/checkout.js"];

type RazorpayOptions = Record<string, unknown> & { handler?: () => void; modal?: { ondismiss?: () => void } };
declare global { interface Window { Razorpay?: new (o: RazorpayOptions) => { open: () => void } } }

function loadScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    if (document.querySelector(`script[src="${src}"]`) && window.Razorpay) return resolve();
    const s = document.createElement("script");
    s.src = src; s.async = true; s.onload = () => resolve(); s.onerror = () => reject(new Error("Could not load the payment window."));
    document.head.appendChild(s);
  });
}

export const canContinue = (p: Payment) => p.status === "pending" && (!!p.checkout_url || p.checkout?.sdk === "razorpay");

/** Continue the provider's own checkout. Returns true if the browser is leaving the page or a dialog was opened. */
export async function continueCheckout(p: Payment, onDone: () => void): Promise<boolean> {
  if (p.checkout_url) {
    const u = new URL(p.checkout_url);
    if (u.protocol !== "https:" || !REDIRECT_HOSTS.includes(u.hostname)) throw new Error("Unexpected checkout address.");
    window.location.assign(u.toString());
    return true;
  }
  const c = p.checkout;
  if (c?.sdk === "razorpay") {
    if (!SCRIPT_URLS.includes(c.script_url)) throw new Error("Unexpected checkout script.");
    await loadScript(c.script_url);
    if (!window.Razorpay) throw new Error("Payment window is unavailable.");
    new window.Razorpay({ ...c.options, handler: onDone, modal: { ondismiss: onDone } }).open();
    return true;
  }
  return false;
}
