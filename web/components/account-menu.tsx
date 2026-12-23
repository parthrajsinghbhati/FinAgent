import { Show, SignInButton, UserButton } from "@clerk/nextjs";
import Link from "next/link";
import { clerkConfigured } from "@/lib/clerk-config";

export function AccountMenu() {
  if (!clerkConfigured()) return <span className="ml-auto text-xs text-muted-foreground">Account setup pending</span>;
  return (
    <div className="ml-auto flex items-center gap-4 text-sm">
      <Show when="signed-out">
        <SignInButton mode="modal"><button className="rounded-lg border border-border px-3 py-2 font-medium">Sign in</button></SignInButton>
      </Show>
      <Show when="signed-in">
        <Link href="/reports" className="font-medium text-primary hover:underline">My reports</Link>
        <UserButton />
      </Show>
    </div>
  );
}
