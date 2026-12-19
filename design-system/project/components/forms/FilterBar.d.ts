import * as React from 'react';
export interface FilterBarProps {
  /** TextInput size="control", Select, Checkbox */
  children: React.ReactNode;
  /** Result count line, e.g. "50 shown of 212 matching (309 total)" */
  count?: React.ReactNode;
  /** Shows a "Clear filters" link */
  onReset?: () => void;
  style?: React.CSSProperties;
}
export function FilterBar(props: FilterBarProps): JSX.Element;
