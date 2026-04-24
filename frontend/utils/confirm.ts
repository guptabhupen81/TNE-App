import { Alert, Platform } from 'react-native';

type Button = { text: string; style?: 'default' | 'cancel' | 'destructive'; onPress?: () => void | Promise<void> };

/**
 * Cross-platform confirm dialog. On web, Alert.alert uses window.alert (no callbacks),
 * so we fall back to window.confirm for 2-button dialogs.
 */
export function confirm(title: string, message: string | undefined, buttons: Button[]): void {
  if (Platform.OS === 'web') {
    const destructive = buttons.find(b => b.style === 'destructive' || b.style === 'default');
    const cancel = buttons.find(b => b.style === 'cancel');
    const ok = destructive || buttons[buttons.length - 1];
    // eslint-disable-next-line no-alert
    const result = (typeof window !== 'undefined' && typeof window.confirm === 'function')
      ? window.confirm(`${title}${message ? `\n\n${message}` : ''}`)
      : true;
    if (result) ok?.onPress?.(); else cancel?.onPress?.();
    return;
  }
  Alert.alert(title, message, buttons as any);
}
