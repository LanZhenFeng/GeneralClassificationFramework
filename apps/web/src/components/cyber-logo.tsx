export function CyberLogo({ size = "md" }: { size?: "sm" | "md" | "lg" }) {
  const sizeMap = { sm: "text-lg", md: "text-2xl", lg: "text-4xl" };
  return (
    <div className={`font-mono font-bold ${sizeMap[size]} tracking-wider`}>
      <span className="text-[var(--color-neon-cyan)] neon-text">G</span>
      <span className="text-[var(--color-neon-magenta)] neon-text-magenta">C</span>
      <span className="text-[var(--color-neon-cyan)] neon-text">F</span>
    </div>
  );
}
