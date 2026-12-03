import { useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router";

import { Button } from "../components/Button";
import { useOrg } from "../features/organizations/OrgContext";

import { AccountMenu } from "./AccountMenu";
import { OrgSwitcher } from "./OrgSwitcher";
import { visibleNav } from "./navigation";
import styles from "./Shell.module.css";

export function Shell({ children }: { children: ReactNode }) {
  const { orgId, membership, organization } = useOrg();
  const [navOpen, setNavOpen] = useState(false);
  const { pathname } = useLocation();
  const [seen, setSeen] = useState(pathname);
  if (seen !== pathname) {
    setSeen(pathname);
    setNavOpen(false); // close the drawer after navigating
  }

  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <Button
          variant="secondary"
          className={styles.menuButton}
          aria-expanded={navOpen}
          aria-controls="primary-nav"
          onClick={() => setNavOpen(!navOpen)}
        >
          Menu
        </Button>
        <span className={styles.brand}>CORE</span>
        <span className={styles.spacer} />
        <OrgSwitcher />
        <AccountMenu />
      </header>
      <nav
        id="primary-nav"
        aria-label={`${organization.name} navigation`}
        className={`${styles.nav} ${navOpen ? styles.open : ""}`}
      >
        <ul>
          {visibleNav(membership.role).map((item) => (
            <li key={item.to || "home"}>
              <NavLink to={`/orgs/${orgId}${item.to ? `/${item.to}` : ""}`} end={item.to === ""}>
                {item.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <main className={styles.main}>{children}</main>
    </div>
  );
}
