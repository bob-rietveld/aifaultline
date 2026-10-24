import * as React from 'react';
/**
 * @startingPoint section="Content" subtitle="Research paper row with authors, badges and summary" viewport="700x380"
 */
export interface PaperItemProps {
  title: React.ReactNode;
  href?: string;
  /** Adds a "signatory author" badge when a letter signatory is an author */
  signatory?: boolean;
  authors?: Array<{ name: string; signatory?: boolean }>;
  venue?: string;
  date?: string;
  /** Accent badge */
  theme?: string;
  /** Gray badge: arXiv, OpenAlex, NBER, lab */
  source?: string;
  peerReviewed?: boolean;
  citations?: number;
  overviewHref?: string;
  /** Collapsible under a "summary" disclosure */
  summary?: string;
  /** Extra content, e.g. a stance rationale */
  children?: React.ReactNode;
  style?: React.CSSProperties;
}
export function PaperItem(props: PaperItemProps): JSX.Element;
