"use client";

import { motion } from "framer-motion";

import { pageEnter } from "@/design/motion";

/**
 * Route enter transition. A template (not a layout) re-mounts on every
 * navigation, giving one subtle fade + 6px rise. Deliberately no exit
 * animation: leaving a page should never delay the next one.
 */
export default function Template({ children }: { children: React.ReactNode }) {
  return (
    <motion.div variants={pageEnter} initial="hidden" animate="visible" className="min-h-full lg:h-full">
      {children}
    </motion.div>
  );
}
