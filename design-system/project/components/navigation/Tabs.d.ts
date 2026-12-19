import * as React from 'react';
export interface TabsProps {
  tabs: Array<{ id: string; label: React.ReactNode }>;
  active?: string;
  onChange?: (id: string) => void;
  style?: React.CSSProperties;
}
export function Tabs(props: TabsProps): JSX.Element;
