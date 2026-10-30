// The sample data's pretend network. Every sample call waits a moment like a real request;
// in development, Profile has a switch that makes them all fail, to try the "Try again" screens.
// The real API calls will fail on their own when there is no internet or the server has a problem.

let failing = false;

export function setSampleFailure(on: boolean) {
  failing = on;
}

export function isSampleFailing() {
  return failing;
}

export async function sampleDelay(ms: number) {
  await new Promise((resolve) => setTimeout(resolve, ms));
  if (failing) {
    throw new Error('Sample: the request failed');
  }
}