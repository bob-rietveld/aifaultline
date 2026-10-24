import * as React from 'react';
/**
 * @startingPoint section="Navigation" subtitle="Site header with brand, sections, search and dark-mode toggle" viewport="1000x60"
 */
export interface SiteNavProps {
  /** Key of the current section; gets the 2px accent underline */
  active?: string;
  /** [key, label] pairs. Default: The debate · Research · Authors · News · About */
  items?: Array<[string, string]>;
  onNavigate?: (key: string) => void;
  search?: boolean;
  onToggleTheme?: () => void;
  /** Current theme; button shows the other option as a word */
  theme?: 'light' | 'dark';
  brand?: string;
  style?: React.CSSProperties;
}
export function SiteNav(props: SiteNavProps): JSX.Element;
