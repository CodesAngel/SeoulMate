"use client";

import { Play } from "lucide-react";
import { useState } from "react";
import { TrailerModal } from "@/components/trailer-modal";

export function TrailerButton({ title, youtubeKey }: { title: string; youtubeKey: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="primary-button" onClick={() => setOpen(true)}>
        <Play size={17} fill="currentColor" aria-hidden="true" /> Watch trailer
      </button>
      <TrailerModal isOpen={open} onClose={() => setOpen(false)} dramaTitle={title} youtubeKey={youtubeKey} />
    </>
  );
}
