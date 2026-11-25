// Adds settings that must stay out of git when the app is built:
// - the Google Maps keys: locally from mobile/.env.local, in EAS builds from the project's
//   environment variables on expo.dev. Expo Go ignores them and uses Expo's own key.
// - Firebase's google-services.json for Android push notifications: locally mobile/google-services.json,
//   in EAS builds the GOOGLE_SERVICES_JSON file variable on expo.dev.
module.exports = ({ config }) => ({
  ...config,
  android: {
    ...config.android,
    googleServicesFile: process.env.GOOGLE_SERVICES_JSON ?? './google-services.json',
  },
  extra: {
    ...config.extra,
    posthogProjectToken: process.env.POSTHOG_PROJECT_TOKEN,
    posthogHost: process.env.POSTHOG_HOST,
  },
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