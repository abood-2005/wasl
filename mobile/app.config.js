// Adds the Google Maps keys to app.json's settings when the app is built, so they never go in git.
// Locally they come from mobile/.env.local; for EAS builds, from the project's environment variables
// on expo.dev. Expo Go ignores them and uses Expo's own key.
module.exports = ({ config }) => ({
  ...config,
  plugins: [
    ...config.plugins,
    [
      'react-native-maps',
      {
        iosGoogleMapsApiKey: process.env.GOOGLE_MAPS_IOS_KEY,
        androidGoogleMapsApiKey: process.env.GOOGLE_MAPS_ANDROID_KEY,
      },
    ],
  ],
});