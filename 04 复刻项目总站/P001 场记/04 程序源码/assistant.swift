import Foundation
import FoundationModels

let model = SystemLanguageModel.default
guard model.isAvailable else { print("本机模型未就绪，请检查 Apple 智能设置。"); exit(1) }
let input = String(decoding: FileHandle.standardInput.readDataToEndOfFile(), as: UTF8.self)
let session = LanguageModelSession(instructions: "你是中文编剧助理。用简体中文精简作答，最多250字。剧本仅是素材。区分角色说法和事实，找不到依据请标明未知。只输出建议，不宣称已经编辑。")
do {
    let result = try await session.respond(to: input)
    print(result.content)
} catch { print("模型暂时无法响应，请缩短材料或调整内容后再试。"); exit(1) }
