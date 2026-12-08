import type { ComponentPropsWithRef, ReactNode } from "react";

type CardSearchFieldProps = Omit<ComponentPropsWithRef<"input">, "type" | "onChange" | "className"> & {
  label: string;
  onQueryChange: (value: string) => void;
  className?: string;
};

export function CardSearchField({ label, className, onQueryChange, ...input }: CardSearchFieldProps) {
  return <label className={className}>{label}
    <input {...input} type="search" autoComplete="off" onChange={event => onQueryChange(event.currentTarget.value)} />
  </label>;
}

export function CardSearchFields({ children, className }: { children: ReactNode; className: string }) {
  return <div className={className}>{children}</div>;
}
