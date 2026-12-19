Top bar on every page: ✊ brand, five sections, search field, "Dark"/"Light" text toggle.
```jsx
<SiteNav active="debate" onNavigate={setPage} onToggleTheme={toggle} />
```
- Below 980px the source collapses items behind a "☰ menu" button; active item then gets a soft accent fill.
