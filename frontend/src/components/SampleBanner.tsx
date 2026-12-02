/* Shown above pages that still use sample content while the real run is selected. */
export function SampleBanner() {
  return (
    <div className="sbanner">
      <div className="container">
        <b>Sample content.</b> This page uses sample questions and votes for layout review. The real run lives on the <a href="#/ranking">Ranking</a> page.
      </div>
    </div>
  );
}
