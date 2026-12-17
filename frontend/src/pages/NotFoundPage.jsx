import { Link } from "react-router-dom";
import styles from "./NotFoundPage.module.css";

export function NotFoundPage() {
  return (
    <section className={styles.wrapper} aria-labelledby="not-found-title">
      <p className={styles.code}>404</p>
      <h2 id="not-found-title" className={styles.title}>
        Page not found
      </h2>
      <p className={styles.description}>
        The requested route does not exist in the FrostFlow AI operations
        dashboard.
      </p>
      <Link to="/" className={styles.backLink}>
        Return to Overview
      </Link>
    </section>
  );
}
