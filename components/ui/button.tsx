// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { clsx } from "clsx";
import type { ComponentProps } from "react";
import { twMerge } from "tailwind-merge";

const styles = {
  primary: "bg-primary text-on-primary hover:bg-primary-hover",
  outline: "border border-divider bg-surface text-primary hover:bg-canvas",
  ghost: "text-secondary hover:bg-canvas hover:text-ink",
};

export function Button({
  className, variant = "outline", type = "button", ...props
}: ComponentProps<"button"> & { variant?: keyof typeof styles }) {
  return (
    <button
      type={type}
      className={twMerge(clsx(
        "inline-flex min-h-10 shrink-0 items-center justify-center gap-2 rounded-lg px-3 text-sm font-medium [&_svg]:size-4 [&_svg]:shrink-0",
        styles[variant],
        className,
      ))}
      {...props}
    />
  );
}
