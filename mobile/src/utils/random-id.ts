// A random id in the UUID form ("3f2b8c1e-…"), such as the one each order is sent with, so a
// request sent twice (the first answer was lost) can't place the same order twice.
export function randomId(): string {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (char) => {
    const digit = Math.floor(Math.random() * 16);
    return (char === 'x' ? digit : (digit % 4) + 8).toString(16);
  });
}