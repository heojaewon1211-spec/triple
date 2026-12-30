# 트리플 소개 사이트

트리플 2.8.1을 소개하는 페이지입니다. Vite, React, TypeScript, [Motion](https://motion.dev)으로 만들었습니다.

```sh
npm install
npm run dev      # http://localhost:5173
npm run build    # dist/ 에 만들어집니다. 어느 폴더에 올려도 됩니다.
```

| 바꾸고 싶은 것 | 파일 |
| --- | --- |
| 만든 사람 소개, 이메일, 링크 | `src/content/me.ts` |
| 버전, 받기 링크, 날짜별 커밋 | `src/content/release.ts` |
| 섹션 | `src/sections/` |
| 점 세 개짜리 커서와 위쪽 막대 | `src/engine/` |
| 시연 영상 장면 | `src/demo/` |

## 시연 영상

영상은 녹화한 것이 아니라 `src/demo/Demo.tsx`를 한 프레임씩 그려서 만듭니다. 장면은 http://localhost:5173/film.html 에서
바로 볼 수 있습니다. 고친 뒤에는 `npm run dev -- --port 5173`을 켜 둔 채로 다시 뽑습니다(playwright, ffmpeg, numpy 필요).

```sh
node scripts/render-demo.mjs         # 둘 다. wide 나 tall 하나만 뽑을 수도 있습니다.
```

실제로 녹화한 영상이 생기면 `public/demo-wide.mp4`(가로)와 `public/demo-tall.mp4`(휴대폰용 세로)를 바꾸고,
장면 시간을 `src/demo/cues.ts`에 맞추면 됩니다. 페이지 색이 그 시간표를 따라 바뀝니다.

글꼴은 Do Hyeon과 Pretendard이고 둘 다 SIL Open Font License입니다.
