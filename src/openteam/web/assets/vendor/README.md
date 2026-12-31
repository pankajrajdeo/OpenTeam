# Third-party files

The only JavaScript in OpenTeam that OpenTeam did not write. All are MIT. Each file is an unchanged copy from the
package on registry.npmjs.org (the archive was checked against the registry's SHA-512). Temml draws formulas as
MathML and has the mhchem commands built in. Mermaid draws diagrams and runs only inside the sandboxed frame.html.
xterm.js and three of its add-ons (fit, search, web links) draw the terminal; they are loaded only when a terminal is opened. Each has its
licence beside it (`xterm-LICENSE.txt`, `xterm-addon-*-LICENSE.txt`). A `.mjs` file of a package is kept with the ending `.js`, which
the server knows.

To update: take the same files from a newer package, put the version in the names, and update this table.

| File | Package file | SHA-256 |
|---|---|---|
| `temml-0.14.1.js` | temml@0.14.1 `dist/temml.mjs` | `761e46717adae3eb72ff6181cd7c5ba7b38cf78da49589a349b410c2d59b83a0` |
| `temml-0.14.1.css` | temml@0.14.1 `dist/Temml-Local.css` | `544f4e3fee4c36f4568e4f145fa626dc9573c5f4c96c523aadcc433c3989a239` |
| `Temml.woff2` | temml@0.14.1 `dist/Temml.woff2` | `fc70501355ae6d38ff0b80f825af153557d5f2f474198d6b9b7dd2d3a291a0cc` |
| `mermaid-13.0.0.min.js` | mermaid@13.0.0 `dist/mermaid.min.js` | `bf855332d909c8a5ec994c173e012110dea009ff1fc5d562cd736a76d4971bc5` |
| `xterm-6.0.0.js` | @xterm/xterm@6.0.0 `lib/xterm.mjs` | `b336ec65a086c056d4804b3d4c2347da5663d3f23c3f25be866467bd8857ad59` |
| `xterm-6.0.0.css` | @xterm/xterm@6.0.0 `css/xterm.css` | `854a7c0fb70e8b1a083c16797ab827299fb18744f5ad34f227b48337e33293c6` |
| `xterm-addon-fit-0.11.0.js` | @xterm/addon-fit@0.11.0 `lib/addon-fit.mjs` | `2d87e1bddc73be9111de8beee5370c3bb7aac9c94e18e6f245f02ca741ef1769` |
| `xterm-addon-search-0.16.0.js` | @xterm/addon-search@0.16.0 `lib/addon-search.mjs` | `3ea90162233f867b938cd29b8ad98f589643436bbb5445bd11b825dc99ff0c04` |
| `xterm-addon-web-links-0.12.0.js` | @xterm/addon-web-links@0.12.0 `lib/addon-web-links.mjs` | `cce9cc1905c4d369dfa70ef0ed1eea12700754818a6c480d1fd94895dddd1a25` |
