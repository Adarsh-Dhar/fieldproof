import { NavLink } from "react-router-dom";

/** Route-based tabs. `items` are {to,label,end?}; active state comes from
 *  NavLink so nested routes highlight their parent tab. */
export default function Tabs({ items }: {
  items: { to: string; label: string; end?: boolean }[];
}) {
  return (
    <nav className="ui-tabs" role="tablist">
      {items.map((t) => (
        <NavLink key={t.to} to={t.to} end={t.end}
                  className={({ isActive }) => `ui-tab${isActive ? " active" : ""}`}
                  role="tab">
          {t.label}
        </NavLink>
      ))}
    </nav>
  );
}
