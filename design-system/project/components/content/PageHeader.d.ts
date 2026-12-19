import * as React from 'react';
export interface PageHeaderProps {
  /** h1: often a plain question */
  title: React.ReactNode;
  /** 1–3 sentence lede in ink-2 */
  sub?: React.ReactNode;
  /** Breadcrumb/back link above the title */
  back?: React.ReactNode;
  style?: React.CSSProperties;
}
export function PageHeader(props: PageHeaderProps): JSX.Element;
export interface SectionHeadingProps { children: React.ReactNode; /** Right-aligned link, e.g. "All 309 papers" */ aside?: React.ReactNode; style?: React.CSSProperties; }
export function SectionHeading(props: SectionHeadingProps): JSX.Element;
