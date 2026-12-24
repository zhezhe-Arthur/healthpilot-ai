from langgraph.checkpoint.memory import InMemorySaver

from app.agent.health_agent import create_health_agent
from app.memory.checkpointer import build_thread_config, create_thread_id


def main():
    agent = create_health_agent(InMemorySaver())
    result = agent.invoke({
        "messages": [
            {
                "role": "user",
                "content": (
                    "请使用 read_file 工具读取 "
                    "/skills/weekly-planning/SKILL.md，"
                    "然后根据文件内容说明："
                    "HealthPilot 是否需要每日打卡？"
                    "七天计划如何确认生效？"
                )
            }
        ]
    }, config=build_thread_config(create_thread_id()))

    print("========== 工具调用 ==========")

    for message in result["messages"]:
        for call in getattr(message, "tool_calls", []):
            print(call["name"], call["args"])

    print("\n========== Agent 回复 ==========")
    print(result["messages"][-1].content)


if __name__ == "__main__":
    main()
