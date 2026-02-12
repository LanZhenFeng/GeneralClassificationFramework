"use client";

import * as React from "react";
import { type VariantProps } from "class-variance-authority";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface CyberButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  glitch?: boolean;
}

export const CyberButton = React.forwardRef<HTMLButtonElement, CyberButtonProps>(
  ({ className, glitch = false, children, ...props }, ref) => {
    return (
      <Button
        ref={ref}
        className={cn(
          "relative overflow-hidden group font-mono tracking-wider uppercase transition-all duration-300",
          // Default cyan glow for primary
          props.variant === "default" || !props.variant 
            ? "bg-[var(--color-neon-cyan)] text-black hover:bg-[var(--color-neon-cyan)] hover:shadow-[0_0_20px_rgba(0,240,255,0.4)] border-none"
            : "",
          // Outline variant
          props.variant === "outline"
            ? "border-[var(--color-neon-magenta)]/50 text-[var(--color-neon-magenta)] hover:bg-[var(--color-neon-magenta)]/10 hover:border-[var(--color-neon-magenta)] hover:shadow-[0_0_15px_rgba(255,0,255,0.2)]"
            : "",
          className
        )}
        {...props}
      >
        <span className="relative z-10 flex items-center gap-2">{children}</span>
        
        {/* Glitch overlay effect */}
        {glitch && (
          <span className="absolute inset-0 bg-white/20 translate-x-[-100%] group-hover:translate-x-[100%] transition-transform duration-500 skew-x-12" />
        )}
      </Button>
    );
  }
);
CyberButton.displayName = "CyberButton";
