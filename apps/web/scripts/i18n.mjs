// Checks the two interface languages (run in CI):
//  1. fa.json and en.json have exactly the same keys, and each key has the same {placeholders} in both.
//  2. Every key the code uses — t("…") — exists, including the families built from data: errors.<code>,
//     permission.<key>, role.<key> and role.<key>.desc (read from the API's permission catalogue).
//  3. No value is empty.
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const en = JSON.parse(readFileSync(join(root, "src/i18n/locales/en.json"), "utf8"));
const fa = JSON.parse(readFileSync(join(root, "src/i18n/locales/fa.json"), "utf8"));
const problems = [];

const forms = (v) => (typeof v === "string" ? [v] : Object.values(v));
const holes = (v) => [...new Set(forms(v).flatMap((s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1])))].filter((h) => h !== "count").sort().join(",");

for (const k of Object.keys(en)) if (!(k in fa)) problems.push(`fa.json is missing "${k}"`);
for (const k of Object.keys(fa)) if (!(k in en)) problems.push(`en.json is missing "${k}" (only in fa.json)`);
for (const [k, v] of Object.entries(en)) {
  if (forms(v).some((s) => !s.trim())) problems.push(`en "${k}" is empty`);
  if (k in fa) {
    if (forms(fa[k]).some((s) => !s.trim())) problems.push(`fa "${k}" is empty`);
    if (holes(v) !== holes(fa[k])) problems.push(`"${k}" placeholders differ: en {${holes(v)}} fa {${holes(fa[k])}}`);
  }
}

// The API validates administrators' overrides of interface texts against this list (key, placeholders, plural).
const catalogue_ = {};
for (const [k, v] of Object.entries(en)) {
  const all = [...new Set(forms(v).flatMap((s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1])))].sort();
  catalogue_[k] = { holes: all, plural: typeof v !== "string" };
}
const messagesPath = join(root, "../api/app/data/messages.json");
const messagesJson =
  "{\n" +
  Object.keys(catalogue_)
    .sort()
    .map((k) => `${JSON.stringify(k)}: ${JSON.stringify(catalogue_[k])}`)
    .join(",\n") +
  "\n}\n";
let current = "";
try {
  current = readFileSync(messagesPath, "utf8");
} catch {}
if (current !== messagesJson) {
  writeFileSync(messagesPath, messagesJson);
  problems.push("apps/api/app/data/messages.json was out of date; it has been rewritten (commit it)");
}

function* files(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* files(p);
    else if (/\.(tsx?|mjs)$/.test(name)) yield p;
  }
}
const used = new Set();
for (const f of files(join(root, "src"))) {
  const src = readFileSync(f, "utf8");
  for (const m of src.matchAll(/\bt\(\s*"([^"]+)"/g)) used.add(m[1]);
  for (const m of src.matchAll(/\bt\(\s*`([^`$]+)`/g)) used.add(m[1]);
  // t(cond ? "a" : "b")
  for (const m of src.matchAll(/\bt\(\s*[\w.!]+(?:\s*===\s*"\w+")?\s*\?\s*"([^"]+)"\s*:\s*"([^"]+)"/g)) used.add(m[1]), used.add(m[2]);
}

// Families built from data.
const catalogue = readFileSync(join(root, "../api/app/services/permissions.py"), "utf8");
for (const m of catalogue.matchAll(/Permission\("([a-z_.]+)"/g)) used.add(`permission.${m[1]}`);
for (const m of catalogue.matchAll(/SystemRole\(\s*\n?\s*"?([A-Za-z_]+)"?,/g)) {
  const key = m[1] === "MEMBER" ? "member" : m[1] === "SUPER_ADMIN" ? "super_admin" : m[1];
  used.add(`role.${key}`);
  used.add(`role.${key}.desc`);
}
const errorsTs = readFileSync(join(root, "src/lib/errors.ts"), "utf8");
const known = errorsTs.slice(errorsTs.indexOf("new Set(["), errorsTs.indexOf("]);"));
for (const m of known.matchAll(/"([a-z_]+)"/g)) used.add(`errors.${m[1]}`);
for (const r of ["too_short", "too_long", "needs_letter_and_digit"]) used.add(`password.rule.${r}`);
for (const f of ["email", "display_name", "password", "new_email", "key", "name_en", "name_fa"]) used.add(`field.invalid.${f}`);
for (const o of ["light", "dark", "system"]) used.add(`chrome.theme.${o}`);
// Every action the API writes to the activity log has a label, and every filter group in the audit page.
const apiDir = join(root, "../api/app");
const walkPy = function* (dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* walkPy(p);
    else if (name.endsWith(".py")) yield p;
  }
};
for (const f of walkPy(apiDir)) {
  const py = readFileSync(f, "utf8");
  for (const m of py.matchAll(/audit\(\s*db,\s*"([a-z_.]+)"/g)) used.add(`audit.action.${m[1]}`);
  // The owner routes' helper: _audit(db, request, p, "business.created", b, ...).
  for (const m of py.matchAll(/_audit\(\s*db,\s*request,\s*p,\s*"([a-z_.]+)"/g)) used.add(`audit.action.${m[1]}`);
}
// Actions whose names are chosen at run time.
for (const a of ["directory.business_unverified", "directory.category_disabled", "directory.duplicate_confirmed", "directory.duplicate_dismissed"]) used.add(`audit.action.${a}`);
const auditPage = readFileSync(join(root, "src/app/[locale]/(app)/admin/audit/page.tsx"), "utf8");
const groups = auditPage.match(/ACTION_GROUPS = \[([^\]]+)\]/)[1];
for (const m of groups.matchAll(/"([a-z_.]+)"/g)) used.add(`audit.group.${m[1]}`);

// Phase 1B registries (read from the API code, like the permission catalogue).
const registry = readFileSync(join(root, "../api/app/services/registry.py"), "utf8");
for (const m of registry.matchAll(/Setting\("([a-z_.]+)",\s*"\w+",\s*[^,]+,\s*"([a-z_]+)"/g)) {
  used.add(`setting.${m[1]}`);
  used.add(`setting.${m[1]}.help`);
  used.add(`settings.group.${m[2]}`);
}
for (const m of registry.matchAll(/Feature\("([a-z_]+)"/g)) {
  used.add(`feature.${m[1]}`);
  used.add(`feature.${m[1]}.desc`);
}
const notif = readFileSync(join(root, "../api/app/services/notifications.py"), "utf8");
for (const m of notif.matchAll(/Category\("([a-z_]+)"/g)) {
  used.add(`notification.category.${m[1]}`);
  used.add(`notification.category.${m[1]}.desc`);
}
for (const m of notif.matchAll(/NotificationKind\("([a-z_.]+)"/g)) {
  if (m[1] === "admin.announcement") continue; // its text is the administrator's own, in both languages
  used.add(`notification.${m[1]}.title`);
  used.add(`notification.${m[1]}.body`);
}
const moderation = readFileSync(join(root, "../api/app/services/moderation.py"), "utf8");
const tuple = (name) => [...moderation.match(new RegExp(`${name}: tuple\\[str, \\.\\.\\.\\] = \\(([^)]*)\\)`))[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
for (const st of tuple("STATUSES")) used.add(`moderation.status.${st}`);
for (const r of [...tuple("REASONS"), ...tuple("REPORT_REASONS")]) used.add(`moderation.reason.${r}`);
for (const to of ["published", "rejected", "suspended"]) for (const f of ["to", "done", "confirm"]) used.add(`moderation.${f}.${to}`);
for (const to of ["draft", "pending", "published", "archived"]) for (const f of ["move", "moved"]) used.add(`media.${f}.${to}`);
for (const v of ["public", "private"]) used.add(`media.visibility.${v}`);
for (const v of ["queued", "sent", "failed"]) used.add(`emailLog.status.${v}`);
for (const v of ["open", "resolved", "dismissed"]) used.add(`reports.status.${v}`);
for (const v of ["fa", "en"]) used.add(`announce.locale.${v}`);
for (const v of ["in_app", "email", "push"]) used.add(`notifications.channel.${v}`);
used.add("errors.invalid_field");

// Phase 2: home page sections and searchable kinds (read from the API code).
const homepage = readFileSync(join(root, "../api/app/services/homepage.py"), "utf8");
for (const m of homepage.matchAll(/Section\("([a-z_]+)"(?:,\s*("[a-z_]+"|None))?/g)) {
  const [key, source] = [m[1], m[2]];
  used.add(`home.section.${key}`);
  if (source === "None") for (const f of ["eyebrow", "body", "cta"]) used.add(`home.section.${key}.${f}`);
  else if (source === '"cities"') used.add(`home.section.${key}.empty`);
  else if (source) for (const f of ["empty", "soon"]) used.add(`home.section.${key}.${f}`);
}
const searchPy = readFileSync(join(root, "../api/app/services/search.py"), "utf8");
for (const m of searchPy.slice(searchPy.indexOf("SEARCHABLE: dict")).matchAll(/Searchable\("([a-z_]+)"/g)) used.add(`search.kind.${m[1]}`);
// Kinds the next phases register; the web app already names them.
for (const k of ["business", "event", "organizer", "category", "all"]) used.add(`search.kind.${k}`);
for (const s of ["relevance", "newest", "name", "date", "distance"]) used.add(`search.sort.${s}`);
for (const k of ["businesses", "events"]) for (const f of ["title", "empty", "soon"]) used.add(`place.${k}.${f}`);

// Phase 3: the directory's families built from data.
const fam = (prefix, keys) => keys.forEach((k) => used.add(`${prefix}.${k}`));
fam("biz.mode", ["physical", "online", "hybrid"]);
fam("biz.operating", ["open", "temporarily_closed", "permanently_closed"]);
const directoryPy = readFileSync(join(root, "../api/app/services/directory.py"), "utf8");
fam("biz.social", [...directoryPy.match(/SOCIAL = \(([^)]*)\)/)[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]));
const directoryRouter = readFileSync(join(root, "../api/app/routers/directory.py"), "utf8");
fam("dir.icon", [...directoryRouter.match(/ICONS = \(([^)]*)\)/)[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]));
fam("reviews.sort", ["newest", "highest", "lowest"]);
fam("owner.part", ["description", "category", "location", "hours", "contact", "languages", "logo", "photos", "services"]);
fam("owner.role", ["owner", "manager", "admin"]);
fam("owner.tab", ["overview", "profile", "locations", "media", "services", "reviews", "offers", "team", "verification", "membership"]);
fam("owner.offerState", ["active", "scheduled", "expired"]);
fam("owner.planName", ["free", "other"]);
fam("owner", ["logo", "cover", "chooseGallery", "paidPlans", "paidPlansBody", "promotion", "promotionBody", "invoices", "invoicesBody"]);
fam("claim.status", ["pending", "code_sent", "approved", "rejected", "cancelled"]);
fam("claim.kind", ["claim", "verification"]);
fam("search.mode", ["physical", "online"]);
fam("dir.admin.dup", ["open", "confirmed", "dismissed"]);
fam("dir.admin.dupReason", ["name", "phone", "website"]);
const moderationRouter = readFileSync(join(root, "../api/app/services/reviews.py"), "utf8");
fam("moderation.type", ["media", ...[...moderationRouter.matchAll(/MODERATABLE\["([a-z_]+)"\]/g)].map((m) => m[1])]);

// Phase 4: events and organizers.
const eventsPy = readFileSync(join(root, "../api/app/services/events.py"), "utf8");
fam("moderation.type", [...eventsPy.matchAll(/MODERATABLE\["([a-z_]+)"\]/g)].map((m) => m[1]));
fam("event.schedule", [...eventsPy.match(/SCHEDULE = \(([^)]*)\)/)[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]));
fam("event.banner", ["rescheduled", "postponed", "cancelled"]);
fam("org.tab", ["overview", "events", "profile", "media", "team", "verification", "promotion"]);
fam("org.when", ["upcoming", "past", "all"]);
fam("org.part", ["name", "description"]);
fam("org", ["logo", "cover", "promote", "promoteBody", "nativeTicketing", "nativeTicketingBody"]);
fam("ev.tab", ["details", "schedule", "venue", "performers", "tickets", "media", "collections", "stats", "promotion"]);
fam("ev.part", ["title", "category", "city", "date", "description", "venue"]);
fam("ev.action", ["reschedule", "postpone", "cancel", "restore"]);
fam("ev.actionHelp", ["reschedule", "postpone", "cancel", "restore"]);
fam("ev.done", ["reschedule", "postpone", "cancel", "restore"]);
fam("ev.repeat", ["weekly", "monthly", "dates"]);
fam("ev.nth", ["1", "2", "3", "4", "last"]);
fam("ev.collectionState", ["pending", "approved", "pinned", "excluded", "auto"]);
fam("ev.admin.tab", ["categories", "collections"]);
fam("ev.admin.list", ["events", "organizers"]);
fam("ev.admin.source", ["organizer", "admin", "rule"]);
fam("search.price", ["all", "free", "paid"]);

// Phase 5: administration and trust.
const trustPy = readFileSync(join(root, "../api/app/services/trust.py"), "utf8");
const signalKinds = [...trustPy.match(/KINDS: tuple\[str, \.\.\.\] = \(([^)]*)\)/)[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
fam("trust.kind", signalKinds);
fam("trust.help", signalKinds);
fam("trust.detail", signalKinds);
fam("trust.status", ["open", "cleared", "actioned"]);
fam("trust.subject", ["user", "network", "content"]);
fam("trust.done", ["cleared", "actioned"]);
const moderatable = [...new Set([...eventsPy.matchAll(/MODERATABLE\["([a-z_]+)"\]/g), ...moderationRouter.matchAll(/MODERATABLE\["([a-z_]+)"\]/g)].map((m) => m[1]))];
fam("appeals.subject", ["media", ...moderatable, "claim", "verification", "account"]);
fam("appeals.status", ["open", "upheld", "denied", "withdrawn"]);
fam("appeals.mine", ["open", "upheld", "denied", "withdrawn"]);
fam("appeals.decision", ["rejected", "suspended"]);
fam("appeals.outcome", ["upheld", "denied"]);
fam("appeals.done", ["upheld", "denied"]);
fam("modrules.tab", ["rules", "reasons"]);
fam("modrules.action", ["reject", "suspend", "report", "appeal"]);
const translationsPy = readFileSync(join(root, "../api/app/services/translations.py"), "utf8");
const translatable = translationsPy.slice(translationsPy.indexOf("TRANSLATABLE: dict"));
fam("tr.content", [...translatable.matchAll(/^    "([a-z_]+)": Translatable\(/gm)].map((m) => m[1]));
fam("tr.field", [...new Set([...translatable.matchAll(/Translatable\(\s*\w+,\s*\(([^)]*)\)/g)].flatMap((m) => [...m[1].matchAll(/"([a-z_]+)"/g)].map((x) => x[1])))]);
fam("tr.tab", ["interface", "content"]);
fam("tr.reset", ["en", "fa"]);
fam("tr.lang", ["en", "fa"]);
fam("tr.form", ["one", "other"]);
fam("tr.missing", ["any", "fa", "en", "none"]);
fam("susp.kind", ["accounts", "content"]);
fam("event.lifecycle", ["upcoming", "ongoing", "completed"]);
fam("audit.action", ["signal.cleared", "signal.actioned"]);

// Phase 6: plans, payments and promotions.
const billingPy = readFileSync(join(root, "../api/app/services/billing.py"), "utf8");
const promotionsPy = readFileSync(join(root, "../api/app/services/promotions.py"), "utf8");
const limitKeys = [...billingPy.match(/LIMITS: tuple\[str, \.\.\.\] = \(([^)]*)\)/)[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
const placementKeys = [...promotionsPy.slice(promotionsPy.indexOf("PLACEMENTS: tuple"), promotionsPy.indexOf("PLACEMENTS_BY_KEY")).matchAll(/Placement\("([a-z_]+)", "([a-z_]+)"/g)].map((m) => m[1]);
fam("billing.limit", limitKeys);
fam("commerce.limit", limitKeys);
fam("promo.placement", placementKeys);
fam("commerce.placementHelp", placementKeys);
fam("commerce.targetKind", ["none", "country", "city", "category"]);
fam("billing.status", ["trialing", "active", "past_due", "paused", "canceled", "expired"]);
fam("billing.payment", ["pending", "succeeded", "failed", "refunded", "partially_refunded", "disputed", "canceled"]);
fam("billing.kind", ["subscription", "renewal", "upgrade", "promotion"]);
fam("billing.interval", ["month", "year"]);
fam("billing.per", ["month", "year"]);
fam("billing.totalPer", ["month", "year"]);
fam("promo.state", ["awaiting_payment", "in_review", "scheduled", "live", "ended", "rejected", "suspended", "archived", "paused"]);
fam("promo.source", ["admin", "credit"]);
fam("commerce.feature", ["memberships", "advertising", "event_promotion", "ticketing"]);
fam("commerce.providerName", ["fake", "stripe"]);
fam("commerce.subject", ["business", "event"]);
fam("commerce.subSource", ["payment", "admin"]);
fam("commerce.duration", ["once", "repeating", "forever"]);
fam("commerce.applies", ["all", "plans", "packages"]);
fam("commerce.kind", ["percent", "fixed"]);
fam("commerce.refundReason", [...billingPy.match(/REFUND_REASONS = \(([^)]*)\)/)[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]));
fam("commerce.disputeStatus", ["open", "closed", "won", "lost", "warning_closed"]);
fam("commerce.issueKind", ["missing_payment", "amount_mismatch", "status_mismatch"]);
fam("owner.tab", ["promotion"]);

// Phase 7: native ticketing.
fam("tk.badge", ["none", "early_bird", "vip"]);
fam("tk.order", ["reserved", "paid", "expired", "canceled", "refunded", "partially_refunded", "disputed"]);
fam("tk.ticket", ["valid", "checkedIn", "canceled", "refunded"]);
fam("tk.state", ["off", "not_started", "ended", "sold_out", "on_sale", "unavailable"]);
fam("tk.reason", ["not_on_sale", "ticketing_unavailable", "event_closed", "sold_out"]);
fam("tk.orderNote", ["expired", "canceled"]);
fam("tk.requestStatus", ["open", "approved", "declined", "withdrawn"]);
fam("tk.scan", ["ok", "duplicate", "invalid", "wrong_event", "canceled", "undone"]);
fam("tk.payout", ["scheduled", "held", "in_transit", "paid", "failed", "canceled"]);
fam("tk.po.status", ["verified", "pending", "incomplete"]);
fam("tk.po.held", ["dispute", "review"]);
fam("tk.admin.section", ["rules", "orders", "payouts", "accounts"]);
fam("tk.admin.scope", ["global", "country", "organizer"]);
fam("tk.org.feePayer", ["buyer", "organizer"]);
fam("tk.org.policy", ["none", "until"]);
fam("tk.org.codeKind", ["percent", "fixed"]);
fam("tk.org.method", ["camera", "typed"]);
fam("ev.tab", ["selling", "attendees", "checkin"]);
fam("org.tab", ["payouts"]);
fam("billing.kind", ["ticket"]);
fam("audit.action", ["ticketing.payout_hold", "ticketing.payout_release", "ticketing.payout_retry"]);

// Phase 8: community, engagement, consent and the newsletter.
const communityPy = readFileSync(join(root, "../api/app/services/community.py"), "utf8");
const communityTypes = [...communityPy.matchAll(/MODERATABLE\["([a-z_]+)"\]/g)].map((m) => m[1]);
fam("moderation.type", communityTypes);
fam("appeals.subject", communityTypes);
const tupleOf = (src, name) => [...src.match(new RegExp(`${name}(?:: [^=]+)? = \\(([^)]*)\\)`))[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
fam("group.privacy", tupleOf(communityPy, "PRIVACY"));
fam("group.privacyHelp", tupleOf(communityPy, "PRIVACY"));
fam("group.posting", tupleOf(communityPy, "POSTING"));
fam("group.role", tupleOf(communityPy, "ROLES"));
fam("group.memberStatus", ["active", "requested", "banned"]);
fam("group.postAction", ["hide", "unhide", "pin", "unpin", "lock", "unlock"]);
fam("group.commentAction", ["hide", "unhide"]);
fam("group.memberAction", ["remove", "ban", "unban"]);
fam("audit.action", ["group.member_removed", "group.member_banned", "group.member_unbanned"]);
fam("audit.action", ["hide", "unhide", "pin", "unpin", "lock", "unlock"].map((a) => `group.post_${a}`));
fam("audit.action", ["hide", "unhide"].map((a) => `group.comment_${a}`));
const notifPy = readFileSync(join(root, "../api/app/services/notifications.py"), "utf8");
fam("notifications.frequency", tupleOf(notifPy, "FREQUENCIES"));
fam("notifications.frequencyHelp", tupleOf(notifPy, "FREQUENCIES"));
fam("notification.soon", ["day", "week"]);
fam("notification.reward", ["none", "granted", "refused", "no_business"]);
fam("notification.change", ["open", "temporarily_closed", "permanently_closed"]);
const consentPy = readFileSync(join(root, "../api/app/services/consent.py"), "utf8");
fam("consent.purpose", tupleOf(consentPy, "PURPOSES"));
fam("consent.unavailable", tupleOf(consentPy, "PURPOSES"));
fam("consent.state", ["none", "pending", "on"]);
fam("consent.action", ["granted", "confirmed", "withdrawn"]);
fam("consent.framework", ["casl", "gdpr", "uk_gdpr", "can_spam", "spam_act", "general"]);
fam("unsub.purpose", ["newsletter", "marketing", "all", "category"]);
fam("reco.reason", ["followed_organizer", "category", "similar_favorite", "viewed", "city", "country"]);
fam("feed.type", ["offer", "event", "collection", "announcement", "group_post"]);
fam("newsletter.status", ["sending", "sent", "skipped"]);
fam("newsletter.section", ["events", "businesses", "offers", "collections", "sponsored"]);
fam("referrals.reward", ["none", "granted", "refused", "no_business"]);

// Phase 9: every analytics metric has a name and a "how it's calculated" line (read from the API's registry), and the
// report screens' families.
const metricsPy = readFileSync(join(root, "../api/app/services/analytics_metrics.py"), "utf8");
for (const m of metricsPy.matchAll(/Metric\("([a-z_.]+)"/g)) {
  used.add(`metric.${m[1]}`);
  used.add(`metric.${m[1]}.desc`);
}
fam("analytics.note", ["no_data", "platform_only", "city_searches_only", "no_conversion", "item_live"]);
fam("analytics.dir", ["up", "down", "same"]);
fam("analytics.period", ["day", "week", "month"]);
fam("analytics.level", ["item", "city", "country", "feature"]);
fam("analytics.kind", ["business", "event", "organizer"]);
const reports = ["overview", "users", "content", "places", "search", "finance", "items"];
fam("analytics.report", reports);
fam("analytics.report", reports.map((r) => `${r}.desc`));
fam("tk.requestStatus", ["open", "approved", "declined", "withdrawn"]);

// The API renders browser pushes and digest emails itself: it reads these labels from a generated file.
const exported = (msgs) => Object.fromEntries(Object.keys(msgs).sort().filter((k) => /^(notification\.|group\.role\.)/.test(k)).map((k) => [k, msgs[k]]));
const textsPath = join(root, "../api/app/data/notification_texts.json");
const textsJson = JSON.stringify({ en: exported(en), fa: exported(fa) }, null, 1) + "\n";
let currentTexts = "";
try {
  currentTexts = readFileSync(textsPath, "utf8");
} catch {}
if (currentTexts !== textsJson) {
  writeFileSync(textsPath, textsJson);
  problems.push("apps/api/app/data/notification_texts.json was out of date; it has been rewritten (commit it)");
}

for (const k of [...used].sort()) if (!(k in en)) problems.push(`code uses "${k}", which en.json doesn't have`);

if (problems.length) {
  console.error(problems.join("\n"));
  console.error(`\n${problems.length} problem(s).`);
  process.exit(1);
}
console.log(`i18n: ${Object.keys(en).length} messages, same keys and placeholders in fa and en; all ${used.size} used keys exist.`);
