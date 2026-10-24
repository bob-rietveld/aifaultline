import * as React from 'react';
export interface AiChipProps {
  /** Link to the about & methods page */
  href?: string;
  children?: React.ReactNode;
  style?: React.CSSProperties;
}
export function AiChip(props: AiChipProps): JSX.Element;
