import { useEffect, useState } from 'react';
import NetInfo from '@react-native-community/netinfo';

export function useOnline(): boolean {
  const [online, setOnline] = useState<boolean>(true);
  useEffect(() => {
    const unsub = NetInfo.addEventListener(state => {
      const isOn = !!state.isConnected && state.isInternetReachable !== false;
      setOnline(isOn);
    });
    NetInfo.fetch().then(state => {
      const isOn = !!state.isConnected && state.isInternetReachable !== false;
      setOnline(isOn);
    });
    return () => unsub();
  }, []);
  return online;
}
