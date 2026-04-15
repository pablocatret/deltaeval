type DataQualityNoticeProps = {
  items: string[];
};

export function DataQualityNotice({ items }: DataQualityNoticeProps) {
  const visibleItems = items.filter(Boolean);
  if (!visibleItems.length) {
    return null;
  }
  return (
    <div className="qualityNotice" role="note" aria-label="Data quality notices">
      <strong>Data quality</strong>
      <ul>
        {visibleItems.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}
