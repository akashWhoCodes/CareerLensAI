// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode, RefObject } from "react";
import { Button } from "./button";

interface DialogFrameProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: ReactNode;
  restoreTo: RefObject<HTMLElement | null>;
  layout?: "center" | "drawer" | "preview";
}

export function DialogFrame({
  open, onClose, title, description, children, restoreTo, layout = "center",
}: DialogFrameProps) {
  return (
    <Dialog.Root open={open} onOpenChange={(nextOpen) => { if (!nextOpen) onClose(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-30 bg-ink/40" />
        <Dialog.Content
          className={`dialog-panel dialog-${layout}`}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            restoreTo.current?.focus();
          }}
          {...(!description ? { "aria-describedby": undefined } : {})}
        >
          <div className="dialog-heading">
            <div className="min-w-0">
              <Dialog.Title className="break-words text-lg font-semibold">{title}</Dialog.Title>
              {description && <Dialog.Description className="mt-1 text-sm text-secondary">{description}</Dialog.Description>}
            </div>
            <Dialog.Close asChild>
              <Button variant="ghost" className="size-11 px-0" aria-label="Close"><X /></Button>
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
