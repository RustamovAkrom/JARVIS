//! Longer texts with headings, lists, links and code, written as Markdown.
//! Much of what is shown was not written that way, and some of it comes from
//! web pages: every line stays a line, and nothing is loaded from the network.

use gpui_kit::ElementId;
use gpui_kit::component::text::TextView;
use gpui_kit::component::tooltip::Tooltip;

/// Can be marked and copied, so the window is not moved from here.
pub fn prose(id: impl Into<ElementId>, text: &str) -> TextView {
    TextView::markdown(id, tidy(text))
        .selectable(true)
        .on_link_click(|address, _, _, cx| {
            if is_page(address) {
                cx.open_url(address);
            }
        })
        // The words of a link say nothing about where it leads.
        .link_tooltip(|address, window, cx| Tooltip::new(address.clone()).build(window, cx))
}

fn is_page(address: &str) -> bool {
    ["https://", "http://"]
        .iter()
        .any(|start| address.starts_with(start))
}

/// Markdown joins lines that belong to one paragraph, takes a line of dashes
/// for a heading above it, deep margins for code, `<name>` for HTML, and loads
/// pictures.
fn tidy(text: &str) -> String {
    let mut out = String::with_capacity(text.len() + 64);
    let mut fence = None;
    let mut lines = text.lines().peekable();
    let mut before = "";
    while let Some(line) = lines.next() {
        let bare = line.trim_start();
        let mark = ["```", "~~~"].into_iter().find(|one| bare.starts_with(one));
        if fence.is_some() || mark.is_some() {
            if fence.is_none() {
                fence = mark;
            } else if mark == fence {
                fence = None;
            }
            out.push_str(line);
            out.push('\n');
            before = "";
            continue;
        }
        if is_rule(bare) {
            if !before.is_empty() {
                out.push('\n');
            }
            out.push_str("---\n\n");
            before = "";
            continue;
        }
        let indent = line.len() - bare.len();
        // Deeper than any list would need.
        let kept = indent.min(if before.is_empty() { 3 } else { 6 });
        out.push_str(&" ".repeat(kept));
        match bare.strip_prefix(['•', '●', '◦']) {
            Some(item) => {
                out.push_str("- ");
                out.push_str(&harmless(item.trim_start()));
            }
            None => out.push_str(&harmless(bare)),
        }
        let next = lines.peek().is_some_and(|next| !next.trim().is_empty());
        if next && !bare.is_empty() && !bare.starts_with(['|', '#']) {
            out.push_str("  "); // the line ends here
        }
        out.push('\n');
        before = bare;
    }
    out
}

/// Only a line drawn with characters.
fn is_rule(line: &str) -> bool {
    let line = line.trim_end();
    let first = line.chars().next().unwrap_or(' ');
    "-=_*─━═".contains(first) && line.chars().count() >= 3 && line.chars().all(|c| c == first)
}

fn harmless(line: &str) -> String {
    let mut out = String::with_capacity(line.len() + 8);
    let mut code = false;
    let mut chars = line.char_indices().peekable();
    while let Some((at, char)) = chars.next() {
        let next = chars.peek().map(|(_, next)| *next);
        let escaped = out.ends_with('\\');
        match char {
            '`' if !escaped => code = !code,
            // A picture becomes a link to it.
            '!' if !code && !escaped && next == Some('[') => continue,
            '<' if !code && !escaped && !is_page(&line[at + 1..]) => out.push('\\'),
            _ => {}
        }
        out.push(char);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_plain_text_keeps_its_lines() {
        assert_eq!(tidy("One\nTwo\n\nThree"), "One  \nTwo\n\nThree\n");
        assert_eq!(tidy("        deep"), "   deep\n", "not code");
        assert_eq!(tidy("Title\n─────\nText"), "Title  \n\n---\n\nText\n");
        assert_eq!(tidy("Total\n---\n5"), "Total  \n\n---\n\n5\n");
        assert_eq!(tidy("• a\n• b"), "- a  \n- b\n");
    }

    #[test]
    fn markdown_stays_markdown() {
        let list = "1. **A** · b\n   words\n   [x.org](https://x.org/a)\n";
        assert_eq!(tidy(list).replace("  \n", "\n"), list);
        let table = "| a | b |\n|---|---|\n| 1 | 2 |\n";
        assert_eq!(tidy(table), table);
        let code = "```rust\nlet a: Vec<u8> = b![1];\n---\n```\n";
        assert_eq!(tidy(code), code);
        assert_eq!(tidy("## Heading\ntext"), "## Heading\ntext\n");
    }

    #[test]
    fn nothing_is_loaded_and_nothing_disappears() {
        assert_eq!(tidy("![a](http://x/y.png)"), "[a](http://x/y.png)\n");
        assert_eq!(tidy("<img src=x> <b>"), "\\<img src=x> \\<b>\n");
        assert_eq!(tidy("`Vec<u8>` a<b"), "`Vec<u8>` a\\<b\n");
        assert_eq!(tidy("<https://x.org>"), "<https://x.org>\n");
        assert_eq!(tidy("\\<b"), "\\<b\n", "not twice");
        assert!(is_page("https://a") && !is_page("file:///c:/x") && !is_page("javascript:1"));
    }
}
