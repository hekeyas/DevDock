"use client";

import { ActionList, ActionMenu } from "@primer/react";
import s from "./RepositoryGroups.module.css";

interface Option {
  value: string;
  label: string;
}

export function RepositoryFilterMenu({
  label,
  value,
  options,
  onChange,
  disabled,
  className,
}: {
  label: string;
  value: string;
  options: Option[];
  onChange: (value: string) => void;
  disabled?: boolean;
  className: string;
}) {
  const selected = options.find((option) => option.value === value);
  return (
    <div className={className}>
      <ActionMenu>
        <ActionMenu.Button
          disabled={disabled}
          className={s.filterButton}
          aria-label={label + "，" + (selected?.label ?? value)}
        >
          {selected?.label ?? value}
        </ActionMenu.Button>
        <ActionMenu.Overlay
          align="end"
          width="auto"
          className={s.filterOverlay}
        >
          <ActionList selectionVariant="single" aria-label={label}>
            {options.map((option) => (
              <ActionList.Item
                key={option.value}
                selected={option.value === value}
                onSelect={() => onChange(option.value)}
              >
                {option.label}
              </ActionList.Item>
            ))}
          </ActionList>
        </ActionMenu.Overlay>
      </ActionMenu>
    </div>
  );
}
