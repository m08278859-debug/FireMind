#define _POSIX_C_SOURCE 200809L

#include "sprongmotion.h"

#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_BLOCKS 256
#define INPUT_LINE_SIZE 4096

static void free_blocks(sm_block *blocks, char **prompts, int count) {
    for (int i = 0; i < count; ++i) {
        free(prompts[i]);
    }
    free(prompts);
    free(blocks);
}

static int parse_threads(const char *value) {
    char *end = NULL;
    errno = 0;
    long parsed = strtol(value, &end, 10);
    if (errno || end == value || *end != '\0' || parsed < 1 || parsed > 16) {
        return -1;
    }
    return (int)parsed;
}

int main(int argc, char **argv) {
    if (argc != 5) {
        fprintf(stderr, "usage: %s MODEL.gguf OUTPUT.bvh METADATA.json THREADS\n", argv[0]);
        return 2;
    }

    const int threads = parse_threads(argv[4]);
    if (threads < 1) {
        fprintf(stderr, "threads must be an integer from 1 to 16\n");
        return 2;
    }

    sm_set_thread_count(threads);
    sm_model model = sm_load_model(argv[1]);
    if (!sm_is_model_valid(model)) {
        fprintf(stderr, "cannot load SprongMotion model: %s\n", sm_get_error());
        return 3;
    }

    sm_block *blocks = calloc(MAX_BLOCKS, sizeof(*blocks));
    char **prompts = calloc(MAX_BLOCKS, sizeof(*prompts));
    if (!blocks || !prompts) {
        fprintf(stderr, "out of memory while preparing motion timeline\n");
        free(blocks);
        free(prompts);
        sm_unload_model(model);
        return 4;
    }

    char line[INPUT_LINE_SIZE];
    int count = 0;
    while (fgets(line, sizeof(line), stdin) != NULL) {
        size_t length = strlen(line);
        while (length > 0 && (line[length - 1] == '\n' || line[length - 1] == '\r')) {
            line[--length] = '\0';
        }
        if (length == 0) {
            continue;
        }
        if (count >= MAX_BLOCKS) {
            fprintf(stderr, "too many motion blocks\n");
            free_blocks(blocks, prompts, count);
            sm_unload_model(model);
            return 5;
        }

        char *first_tab = strchr(line, '\t');
        char *second_tab = first_tab ? strchr(first_tab + 1, '\t') : NULL;
        if (!first_tab || !second_tab || second_tab[1] == '\0') {
            fprintf(stderr, "invalid motion block input\n");
            free_blocks(blocks, prompts, count);
            sm_unload_model(model);
            return 6;
        }
        *first_tab = '\0';
        *second_tab = '\0';

        char *seconds_end = NULL;
        errno = 0;
        float seconds = strtof(line, &seconds_end);
        if (errno || seconds_end == line || *seconds_end != '\0' ||
            seconds < 0.5f || seconds > 10.0f) {
            fprintf(stderr, "motion block duration must be from 0.5 to 10 seconds\n");
            free_blocks(blocks, prompts, count);
            sm_unload_model(model);
            return 7;
        }

        char *seed_end = NULL;
        errno = 0;
        long seed = strtol(first_tab + 1, &seed_end, 10);
        if (errno || seed_end == first_tab + 1 || *seed_end != '\0' ||
            seed < 0 || seed > INT_MAX) {
            fprintf(stderr, "invalid motion seed\n");
            free_blocks(blocks, prompts, count);
            sm_unload_model(model);
            return 8;
        }

        const char *prompt = second_tab + 1;
        prompts[count] = malloc(strlen(prompt) + 1);
        if (!prompts[count]) {
            fprintf(stderr, "out of memory while preparing prompt\n");
            free_blocks(blocks, prompts, count);
            sm_unload_model(model);
            return 4;
        }
        strcpy(prompts[count], prompt);
        blocks[count].prompt = prompts[count];
        blocks[count].seconds = seconds;
        blocks[count].seed = (int)seed;
        ++count;
    }

    if (ferror(stdin) || count == 0) {
        fprintf(stderr, "no valid motion blocks received\n");
        free_blocks(blocks, prompts, count);
        sm_unload_model(model);
        return 9;
    }

    sm_options options = sm_default_options(model);
    sm_motion motion = sm_generate_timeline(model, blocks, count, options);
    if (!sm_is_motion_valid(motion)) {
        fprintf(stderr, "SprongMotion generation failed: %s\n", sm_get_error());
        free_blocks(blocks, prompts, count);
        sm_unload_model(model);
        return 10;
    }

    if (motion.block_count != count || !motion.block_start_frames ||
        motion.frame_count < 1 || motion.fps != 20) {
        fprintf(stderr, "SprongMotion returned an unexpected timeline\n");
        sm_unload_motion(motion);
        free_blocks(blocks, prompts, count);
        sm_unload_model(model);
        return 11;
    }

    if (!sm_export_motion_bvh(motion, argv[2])) {
        fprintf(stderr, "cannot export generated BVH: %s\n", sm_get_error());
        sm_unload_motion(motion);
        free_blocks(blocks, prompts, count);
        sm_unload_model(model);
        return 12;
    }

    FILE *metadata = fopen(argv[3], "wb");
    if (!metadata) {
        fprintf(stderr, "cannot write motion metadata\n");
        sm_unload_motion(motion);
        free_blocks(blocks, prompts, count);
        sm_unload_model(model);
        return 13;
    }
    int write_failed = fprintf(
        metadata,
        "{\"fps\":%d,\"frame_count\":%d,\"block_count\":%d,\"block_start_frames\":[",
        motion.fps, motion.frame_count, motion.block_count
    ) < 0;
    for (int i = 0; i <= motion.block_count && !write_failed; ++i) {
        if (i > 0 && fputc(',', metadata) == EOF) {
            write_failed = 1;
            break;
        }
        if (fprintf(metadata, "%d", motion.block_start_frames[i]) < 0) {
            write_failed = 1;
        }
    }
    if (!write_failed && fputs("]}\n", metadata) == EOF) {
        write_failed = 1;
    }
    if (fclose(metadata) != 0) {
        write_failed = 1;
    }

    if (write_failed) {
        fprintf(stderr, "failed while writing motion metadata\n");
        sm_unload_motion(motion);
        free_blocks(blocks, prompts, count);
        sm_unload_model(model);
        return 14;
    }

    printf("generated %d frames at %d fps across %d blocks\n",
           motion.frame_count, motion.fps, motion.block_count);

    sm_unload_motion(motion);
    free_blocks(blocks, prompts, count);
    sm_unload_model(model);
    return 0;
}
