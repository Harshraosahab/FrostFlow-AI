import { Link } from "react-router-dom";
import styles from "./NotFoundPage.module.css";

export function NotFoundPage() {
  return (
    <section className={styles.wrapper} aria-labelledby="not-found-title">
      <p className={styles.code}>404</p>
      <h1 id="not-found-title" className={styles.title}>
        Page not found
      </h1>
      <p className={styles.description}>
        The requested route does not exist in the FrostFlow AI foundation build.
      </p>
      <Link to="/" className={styles.backLink}>
        Return to overview
      </Link>
    </section>
  );
}
