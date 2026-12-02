import styles from "./LoadingState.module.css";

export function LoadingState({
  label,
  rows = 0,
}: {
  label: string;
  rows?: number;
}) {
  return (
    <div className={rows ? styles.panel : styles.compact} role="status">
      <span className={styles.label}>
        <span className={styles.spinner} aria-hidden="true" />
        {label}
      </span>
      {rows > 0 && (
        <div className={styles.rows} aria-hidden="true">
          {Array.from({ length: rows }, (_, index) => (
            <div key={index} className={styles.row}>
              <span className={styles.tile} />
              <div className={styles.lines}>
                <i />
                <i />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
