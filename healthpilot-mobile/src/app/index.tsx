import { Link } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { Panel, Screen } from '@/components/screen';

export default function TodayScreen() {
  const date = new Intl.DateTimeFormat('zh-CN', {
    month: 'long',
    day: 'numeric',
    weekday: 'long',
  }).format(new Date());

  return (
    <Screen title="今日" subtitle={date}>
      <View style={styles.plan}>
        <Text accessibilityRole="header" style={styles.heading}>今日健康任务</Text>
        <Text style={styles.copy}>接入账号后，这里会显示已确认计划中的今日安排。</Text>
      </View>
      <Panel title="AI 健康助手">
        <Link href="/assistant" asChild>
          <Pressable accessibilityRole="link" style={styles.link}>
            <Text style={styles.linkText}>打开助手</Text>
          </Pressable>
        </Link>
      </Panel>
    </Screen>
  );
}

const styles = StyleSheet.create({
  plan: { backgroundColor: '#173D32', borderRadius: 24, padding: 24, gap: 12 },
  heading: { color: '#FFFFFF', fontSize: 22, fontWeight: '700' },
  copy: { color: '#DCEFE5', fontSize: 16, lineHeight: 25 },
  link: { minHeight: 48, justifyContent: 'center' },
  linkText: { color: '#206347', fontSize: 16, fontWeight: '700' },
});
