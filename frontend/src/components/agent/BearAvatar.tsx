import { BEARS, type BearColor } from "./bearUtils";

export function BearAvatar({
  color,
  size = 26,
  className = "",
}: {
  color: BearColor;
  size?: number;
  className?: string;
}) {
  const bear = BEARS[color];
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full border ${bear.ring} ${className}`}
      style={{ width: size, height: size }}
      title={bear.label}
      aria-hidden="true"
    >
      <img
        src={bear.src}
        alt=""
        className="h-full w-full object-cover"
        draggable={false}
        loading="lazy"
      />
    </span>
  );
}
