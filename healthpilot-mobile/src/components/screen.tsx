import type { ReactNode } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

export function Screen({ title, subtitle, children }: {
  title: string;
  subtitle?: string;
  children: ReactNode;
}) {
  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      contentInsetAdjustmentBehavior="automatic"
    >
      <View style={styles.heading}>
        <Text style={styles.brand}>HealthPilot</Text>
        <Text accessibilityRole="header" style={styles.title}>{title}</Text>
        {subtitle && <Text style={styles.body}>{subtitle}</Text>}
      </View>
      {children}
    </ScrollView>
  );
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View style={styles.panel}>
      <Text accessibilityRole="header" style={styles.panelTitle}>{title}</Text>
      {typeof children === 'string' ? <Text style={styles.body}>{children}</Text> : children}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#F4F8F5' },
  content: { paddingHorizontal: 22, paddingTop: 24, paddingBottom: 32, gap: 16 },
  heading: { gap: 6, marginBottom: 8 },
  brand: { color: '#206347', fontSize: 15, fontWeight: '700', letterSpacing: 1 },
  title: { color: '#152D24', fontSize: 34, fontWeight: '700' },
  body: { color: '#465E53', fontSize: 16, lineHeight: 25 },
  panel: {
    backgroundColor: '#FFFFFF',
    borderWidth: 1,
    borderColor: '#DCE9E1',
    borderRadius: 20,
    padding: 20,
    gap: 8,
  },
  panelTitle: { color: '#152D24', fontSize: 19, fontWeight: '700' },
});
