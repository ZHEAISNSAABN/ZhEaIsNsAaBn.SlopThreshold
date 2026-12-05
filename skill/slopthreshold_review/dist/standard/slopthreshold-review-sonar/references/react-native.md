# React Native & Expo Review Rules

Sources: Expo's official agent skills (`expo/skills`, MIT) and AI docs (docs.expo.dev/llms.txt), Callstack's **react-native-best-practices** skills (from *The Ultimate Guide to React Native Optimization*), and Vercel's react-native skill. All rules in **references/react.md** also apply.

## Version gate
- Check `expo` SDK, `react-native` version, and whether the **New Architecture** (Fabric/TurboModules) is on.
- Check **Expo Router** vs React Navigation before commenting on navigation.
- Flag libraries that **don't support the New Architecture** when it's enabled.

## Lists & rendering
- Long lists use **`FlatList` / `SectionList`** or **FlashList**, never `ScrollView` + `.map()`.
- `keyExtractor` returns **stable ids**. Use `getItemLayout` when rows have a fixed height.
- `renderItem` components are **memoized** (when the compiler is off); no inline heavy work in `renderItem`.
- Avoid **re-rendering the whole screen** on every keystroke or scroll event.

## Animation & the JS thread
- Animations run on the **UI thread**: Reanimated worklets or `useNativeDriver: true`.
- No heavy synchronous work on the JS thread during interactions (parsing big JSON, loops): defer it or move it off the thread.
- Gestures via **react-native-gesture-handler**.

## Images & assets
- Use **`expo-image`** (caching, placeholders) for remote images, with explicit sizes.
- Don't ship oversized images; check **bundle/app size** for new heavy dependencies.

## Platform & layout
- **Safe areas** (`react-native-safe-area-context`) on every screen.
- Keyboard handling on forms (`KeyboardAvoidingView` or a keyboard-aware library); test both iOS and Android.
- `Platform.OS` branches are justified and kept small; prefer platform files (`.ios.tsx` / `.android.tsx`) for big differences.
- **RTL**: support `I18nManager` for RTL languages such as Arabic; use `start`/`end` instead of `left`/`right` in styles.

## Security & data
- **Secrets never in the JS bundle**: anything in the app can be extracted. API keys that matter live on the server.
- Tokens in **`expo-secure-store`** / Keychain, not `AsyncStorage`.
- Validate **deep links** and URL params before using them; don't trust them for auth.
- HTTPS only; no disabled certificate checks.

## Networking & state
- Cancel requests on unmount; handle **offline** and slow-network states.
- Cache server data (TanStack Query or similar) instead of refetching on every focus.

## Accessibility
- `accessibilityLabel` / `accessibilityRole` on touchables and icon-only buttons.
- Touch targets ≥ **44×44**; support dynamic font sizes.

## Expo / EAS
- Native config changes go through **`app.json` / config plugins**, not by editing `ios/` / `android/` in a managed project.
- Env vars: `EXPO_PUBLIC_*` are **public**. Secrets go in EAS secrets, used at build time on the server side only.
- OTA updates (EAS Update) must not include changes that need a new native build.

## Build

- **Hermes** on.
- Android release builds use **R8 minify and resource shrinking**; add keep rules when a library breaks under shrinking.

## Enforcement (recommend in repo)
- `eslint-config-expo` (or `@react-native/eslint-config`), `eslint-plugin-react-hooks` recommended, `typescript-eslint` strict.
- `expo-doctor` in CI, pinned as a devDependency.
