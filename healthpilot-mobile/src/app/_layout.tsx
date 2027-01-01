import { NativeTabs } from 'expo-router/native-tabs';
import { StatusBar } from 'expo-status-bar';

export default function RootLayout() {
  return (
    <>
      <StatusBar style="dark" />
      <NativeTabs backgroundColor="#FFFFFF" indicatorColor="#DCEFE5">
        <NativeTabs.Trigger name="index">
          <NativeTabs.Trigger.Icon sf="calendar" md="today" />
          <NativeTabs.Trigger.Label>今日</NativeTabs.Trigger.Label>
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="assistant">
          <NativeTabs.Trigger.Icon sf="bubble.left" md="chat_bubble" />
          <NativeTabs.Trigger.Label>助手</NativeTabs.Trigger.Label>
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="notifications">
          <NativeTabs.Trigger.Icon sf="bell" md="notifications" />
          <NativeTabs.Trigger.Label>通知</NativeTabs.Trigger.Label>
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="profile">
          <NativeTabs.Trigger.Icon sf="person.crop.circle" md="person" />
          <NativeTabs.Trigger.Label>我的</NativeTabs.Trigger.Label>
        </NativeTabs.Trigger>
      </NativeTabs>
    </>
  );
}
