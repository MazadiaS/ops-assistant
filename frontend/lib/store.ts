/** Something that lives longer than the pages, and that components can watch. */
export abstract class Store {
  private listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  protected tell() {
    for (const listener of this.listeners) listener();
  }
}
