"use client";

import { useState } from "react";

/** Copies text and says so for two seconds. When copying isn't allowed, `copied` stays false. */
export function useCopy() {
  const [copied, setCopied] = useState(false);
  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt("Copy this link:", text);
    }
  }
  return { copied, copy };
}

export const whatsAppHref = (text: string) => `https://wa.me/?text=${encodeURIComponent(text)}`;
