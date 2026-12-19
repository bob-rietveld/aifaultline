Wrapping row of search, selects and checkboxes above a list, with a live count line.
```jsx
<FilterBar count="50 shown of 212 matching (309 total)">
  <TextInput placeholder="Search title, author, venue, abstract…" />
  <Select options={themes} /> <Checkbox label="Signatory authors only" />
</FilterBar>
```
- Always show the count line: shown / matching / total.
