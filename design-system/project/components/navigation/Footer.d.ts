import * as React from 'react';
export interface FooterProps {
  /** Defaults to the standard disclosure footer */
  children?: React.ReactNode;
  style?: React.CSSProperties;
}
export function Footer(props: FooterProps): JSX.Element;
