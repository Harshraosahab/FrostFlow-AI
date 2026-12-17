import { InfoIcon } from "./Icons";
import styles from "./DemoNotice.module.css";

export function DemoNotice({ title = "Demonstration Data", message }) {
  return (
    <div className={styles.notice} role="note">
      <span className={styles.icon}>
        <InfoIcon size={15} />
      </span>
      <div className={styles.content}>
        <span className={styles.title}>{title}:</span>{" "}
        <span className={styles.message}>{message}</span>
      </div>
    </div>
  );
}
