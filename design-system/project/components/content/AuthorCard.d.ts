import * as React from 'react';
export interface AuthorCardProps {
  name: string;
  /** Role · institution */
  role?: string;
  href?: string;
  /** Footer row: StanceBadges, "signatory", paper counts */
  children?: React.ReactNode;
  style?: React.CSSProperties;
}
export function AuthorCard(props: AuthorCardProps): JSX.Element;
export interface AuthorGridProps { children: React.ReactNode; style?: React.CSSProperties; }
export function AuthorGrid(props: AuthorGridProps): JSX.Element;
