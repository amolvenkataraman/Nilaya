import { get, usePref, safeHref, del, post, defineApp, toast, fmtDate } from "@nilaya/sdk";
import { jsx, jsxs, Fragment } from "react/jsx-runtime";
import { useState, useEffect } from "react";
import { useSearchParams, Link } from "react-router";
import { Dialog, Field, Input, Textarea, DialogCancel, Button, AppPage, PageHead, QueryView, cardClass, ItemRow, Icon, chipClass, EmptyState, pageClass, Confirm, SideSection, SideItem, SIDE_EMPTY, DashCard, SkeletonRows, CardCount, CardLink, SettingsSection, SettingRow, Switch } from "@nilaya/sdk/ui";
import { queryOptions, useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
const bookmarksQuery = queryOptions({
  queryKey: ["bookmarks"],
  queryFn: ({ signal }) => get("bookmarks/", void 0, signal)
});
const useBookmarks = () => useQuery(bookmarksQuery);
function useAddBookmark() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b) => post("bookmarks/", b),
    onSuccess: () => qc.invalidateQueries({ queryKey: bookmarksQuery.queryKey })
  });
}
function useDeleteBookmark() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id) => del(`bookmarks/${id}`),
    onSuccess: (_, id) => qc.setQueryData(bookmarksQuery.queryKey, (rows) => rows?.filter((b) => b.id !== id))
  });
}
function tagCounts(rows) {
  const counts = /* @__PURE__ */ new Map();
  for (const b of rows) for (const t of b.tags) counts.set(t, (counts.get(t) ?? 0) + 1);
  return [...counts].sort(([a], [b]) => a.localeCompare(b));
}
function matching(rows, q) {
  const s = q.toLowerCase();
  return rows.filter((b) => b.title.toLowerCase().includes(s) || b.url.toLowerCase().includes(s) || b.tags.some((t) => t.includes(s)));
}
function parseTags(text) {
  const words = text.toLowerCase().split(/[\s,]+/);
  return [...new Set(words.filter(Boolean))];
}
const useNewTab = () => usePref("bookmarks.newTab", true);
const linkProps = (b, newTab) => ({
  href: safeHref(b.url) ?? void 0,
  ...newTab && { target: "_blank", rel: "noopener noreferrer" }
});
function openBookmark(b, newTab) {
  const href = safeHref(b.url);
  if (!href) return;
  if (newTab) window.open(href, "_blank", "noopener,noreferrer");
  else window.location.assign(href);
}
function host(url) {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}
const index = defineApp({
  id: "bookmarks",
  routes: [{ path: "/bookmarks", page: () => Promise.resolve().then(() => BookmarksPage$1), prefetch: (qc) => qc.prefetchQuery(bookmarksQuery) }],
  palette: {
    actions: [{ id: "bookmark-new", label: "New bookmark", icon: "plus", to: "/bookmarks?add=1" }],
    search: () => Promise.resolve().then(() => paletteSearch)
  },
  home: [{ id: "bookmarks", label: "bookmarks", card: () => Promise.resolve().then(() => HomeCard$1), prefetch: (qc) => qc.prefetchQuery(bookmarksQuery) }],
  settings: [{ id: "set-bookmarks", title: "Bookmarks", icon: "link", section: () => Promise.resolve().then(() => Settings$1) }]
});
function AddDialog({ open, onClose, tag }) {
  const add = useAddBookmark();
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [tags, setTags] = useState("");
  const [note, setNote] = useState("");
  useEffect(() => {
    if (!open) return;
    setUrl("");
    setTitle("");
    setTags(tag ?? "");
    setNote("");
  }, [open, tag]);
  const submit = (e) => {
    e.preventDefault();
    add.mutate(
      { url: url.trim(), title: title.trim(), note: note.trim(), tags: parseTags(tags) },
      {
        onSuccess: (b) => {
          toast.show(`Added "${b.title}"`);
          onClose();
        }
      }
    );
  };
  return /* @__PURE__ */ jsx(
    Dialog,
    {
      open,
      onClose,
      title: "Add a bookmark",
      dirty: !!(url.trim() || note.trim()),
      footer: /* @__PURE__ */ jsxs(Fragment, { children: [
        /* @__PURE__ */ jsx("span", { className: "bookmarks-grow" }),
        /* @__PURE__ */ jsx(DialogCancel, {}),
        /* @__PURE__ */ jsx(Button, { variant: "primary", type: "submit", form: "bookmarks-add", disabled: !url.trim() || add.isPending, children: "Add" })
      ] }),
      children: /* @__PURE__ */ jsxs("form", { id: "bookmarks-add", className: "bookmarks-form", onSubmit: submit, children: [
        /* @__PURE__ */ jsx(Field, { label: "Address", children: /* @__PURE__ */ jsx(Input, { type: "url", required: true, placeholder: "https://", value: url, onChange: (e) => setUrl(e.target.value) }) }),
        /* @__PURE__ */ jsx(Field, { label: "Title", hint: "The address, when left empty", children: /* @__PURE__ */ jsx(Input, { value: title, maxLength: 200, onChange: (e) => setTitle(e.target.value) }) }),
        /* @__PURE__ */ jsx(Field, { label: "Tags", hint: "Words separated by spaces: letters, digits, - and _", children: /* @__PURE__ */ jsx(Input, { value: tags, onChange: (e) => setTags(e.target.value) }) }),
        /* @__PURE__ */ jsx(Field, { label: "Note", children: /* @__PURE__ */ jsx(Textarea, { size: "sm", value: note, onChange: (e) => setNote(e.target.value) }) })
      ] })
    }
  );
}
const tagLink = (tag) => `/bookmarks?tag=${encodeURIComponent(tag)}`;
function BookmarksPage() {
  const [params, setParams] = useSearchParams();
  const tag = params.get("tag");
  const all = useBookmarks();
  const [newTab] = useNewTab();
  const remove = useDeleteBookmark();
  const [deleting, setDeleting] = useState(null);
  const setAdding = (on) => setParams((p) => {
    if (on) p.set("add", "1");
    else p.delete("add");
    return p;
  });
  const rows = (all.data ?? []).filter((b) => !tag || b.tags.includes(tag));
  return /* @__PURE__ */ jsxs(
    AppPage,
    {
      toolbar: /* @__PURE__ */ jsxs(Button, { variant: "primary", size: "sm", onClick: () => setAdding(true), children: [
        /* @__PURE__ */ jsx(Icon, { name: "plus", size: 16 }),
        "Add"
      ] }),
      sidebar: /* @__PURE__ */ jsx(Tags, { all: all.data ?? [], tag }),
      children: [
        /* @__PURE__ */ jsxs("div", { className: pageClass(), children: [
          /* @__PURE__ */ jsx(
            PageHead,
            {
              title: tag ? `Tagged ${tag}` : "All bookmarks",
              sub: all.data && `${rows.length} ${rows.length === 1 ? "bookmark" : "bookmarks"}`
            }
          ),
          /* @__PURE__ */ jsx(
            QueryView,
            {
              query: all,
              isEmpty: (d) => d.length === 0,
              empty: /* @__PURE__ */ jsx(EmptyState, { icon: "link", action: /* @__PURE__ */ jsx(Button, { onClick: () => setAdding(true), children: "Add a bookmark" }), children: "No bookmarks yet." }),
              children: () => rows.length ? /* @__PURE__ */ jsx("div", { className: cardClass, children: rows.map((b) => /* @__PURE__ */ jsx(
                ItemRow,
                {
                  icon: "link",
                  title: /* @__PURE__ */ jsx("a", { className: "bookmarks-title", ...linkProps(b, newTab), children: b.title }),
                  sub: /* @__PURE__ */ jsx("span", { className: "bookmarks-host", children: host(b.url) }),
                  meta: /* @__PURE__ */ jsxs(Fragment, { children: [
                    b.tags.map((t) => /* @__PURE__ */ jsx(Link, { to: tagLink(t), className: chipClass({ size: "sm", interactive: true }), children: t }, t)),
                    /* @__PURE__ */ jsx("span", { children: fmtDate(new Date(b.created_at), { day: "numeric", month: "short", year: "numeric" }) })
                  ] }),
                  actions: /* @__PURE__ */ jsx(Button, { variant: "ghost", size: "sm", icon: true, "aria-label": `Delete ${b.title}`, title: "Delete", onClick: () => setDeleting(b), children: /* @__PURE__ */ jsx(Icon, { name: "trash" }) }),
                  children: b.note && /* @__PURE__ */ jsx("p", { className: "bookmarks-note", children: b.note })
                },
                b.id
              )) }) : /* @__PURE__ */ jsxs(EmptyState, { icon: "tag", children: [
                "Nothing is tagged ",
                tag,
                "."
              ] })
            }
          )
        ] }),
        /* @__PURE__ */ jsx(AddDialog, { open: params.has("add"), onClose: () => setAdding(false), tag }),
        /* @__PURE__ */ jsx(
          Confirm,
          {
            open: !!deleting,
            title: "Delete this bookmark?",
            body: deleting?.title,
            onConfirm: () => deleting && remove.mutate(deleting.id),
            onClose: () => setDeleting(null)
          }
        )
      ]
    }
  );
}
function Tags({ all, tag }) {
  const tags = tagCounts(all);
  return /* @__PURE__ */ jsxs(Fragment, { children: [
    /* @__PURE__ */ jsx(SideSection, { children: /* @__PURE__ */ jsx(SideItem, { icon: "link", label: "All bookmarks", count: all.length, active: !tag, to: "/bookmarks" }) }),
    /* @__PURE__ */ jsx(SideSection, { title: "Tags", children: tags.length ? tags.map(([t, n]) => /* @__PURE__ */ jsx(SideItem, { icon: "tag", label: t, count: n, active: t === tag, to: tagLink(t) }, t)) : /* @__PURE__ */ jsx("div", { className: SIDE_EMPTY, children: "No tags yet" }) })
  ] });
}
const BookmarksPage$1 = /* @__PURE__ */ Object.freeze(/* @__PURE__ */ Object.defineProperty({
  __proto__: null,
  default: BookmarksPage
}, Symbol.toStringTag, { value: "Module" }));
function usePaletteSearch(q) {
  const all = useQuery({ ...bookmarksQuery, enabled: q.length > 0 });
  const [newTab] = useNewTab();
  if (!q) return {};
  const found = matching(all.data ?? [], q).slice(0, 8).map(
    (b) => ({
      id: `bookmark-${b.id}`,
      group: "Bookmarks",
      label: b.title,
      icon: "link",
      hint: b.tags.length ? b.tags.join(" · ") : host(b.url),
      run: () => openBookmark(b, newTab)
    })
  );
  return { found, busy: all.isFetching && !all.data };
}
const paletteSearch = /* @__PURE__ */ Object.freeze(/* @__PURE__ */ Object.defineProperty({
  __proto__: null,
  default: usePaletteSearch
}, Symbol.toStringTag, { value: "Module" }));
function HomeCard() {
  const all = useBookmarks();
  const [newTab] = useNewTab();
  return /* @__PURE__ */ jsx(
    DashCard,
    {
      title: "Bookmarks",
      icon: "link",
      titleId: "bookmarks-card-h",
      actions: /* @__PURE__ */ jsxs(Fragment, { children: [
        !!all.data?.length && /* @__PURE__ */ jsx(CardCount, { children: all.data.length }),
        /* @__PURE__ */ jsx("span", { className: "bookmarks-grow" }),
        /* @__PURE__ */ jsx(CardLink, { to: "/bookmarks", children: "Bookmarks" })
      ] }),
      children: /* @__PURE__ */ jsx("div", { className: "bookmarks-card", children: /* @__PURE__ */ jsx(
        QueryView,
        {
          query: all,
          skeleton: /* @__PURE__ */ jsx(SkeletonRows, { rows: 3 }),
          isEmpty: (d) => d.length === 0,
          empty: /* @__PURE__ */ jsxs("p", { className: "bookmarks-empty", children: [
            "No bookmarks yet. ",
            /* @__PURE__ */ jsx(Link, { to: "/bookmarks?add=1", children: "Add one" })
          ] }),
          children: (rows) => rows.slice(0, 5).map((b) => /* @__PURE__ */ jsxs("a", { className: "bookmarks-card-row", ...linkProps(b, newTab), children: [
            /* @__PURE__ */ jsx(Icon, { name: "link", size: 14 }),
            /* @__PURE__ */ jsx("span", { className: "bookmarks-card-title", children: b.title }),
            /* @__PURE__ */ jsx("span", { className: "bookmarks-host", children: host(b.url) })
          ] }, b.id))
        }
      ) })
    }
  );
}
const HomeCard$1 = /* @__PURE__ */ Object.freeze(/* @__PURE__ */ Object.defineProperty({
  __proto__: null,
  default: HomeCard
}, Symbol.toStringTag, { value: "Module" }));
function Settings() {
  const [newTab, setNewTab] = useNewTab();
  return /* @__PURE__ */ jsx(SettingsSection, { id: "set-bookmarks", title: "Bookmarks", description: "Saved in this browser only, so each device can differ.", children: /* @__PURE__ */ jsx("div", { className: cardClass, children: /* @__PURE__ */ jsx(SettingRow, { label: "Open links in a new tab", hint: "On the Bookmarks page, Home's card and in search", inline: true, children: /* @__PURE__ */ jsx(Switch, { checked: newTab, onChange: setNewTab, ariaLabel: "Open links in a new tab" }) }) }) });
}
const Settings$1 = /* @__PURE__ */ Object.freeze(/* @__PURE__ */ Object.defineProperty({
  __proto__: null,
  default: Settings
}, Symbol.toStringTag, { value: "Module" }));
export {
  index as default
};
